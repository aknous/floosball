"""The physical field off the event loop (2026-10-20, step 2 of going live; `docs/PHYSICAL_RESOLVER_AUDIT.md`).

⚠️ WHY. A physical play's field simulation is 55-90 ms of CPU on the dev laptop (~2.45x that on a Fly core), and the sim
runs on the API's OWN event loop -- the loop that answers the health check (see CLAUDE.md's outage note under League
News). Sixteen live games each spending that on the loop would stall every request behind them. So the field runs in a
worker process and the game waits for it without blocking the loop.

Two pieces:
  - `onField(module, name, rng, *args, **kw)` is the one call the physical resolver makes for every field simulation (a
    snap, a kick, a fake). It draws one seed from the caller's stream and runs `module.name(*args, rng=Random(seed),
    **kw)` -- in a worker when the game is being driven by `drive` and a pool is up, inline otherwise. ⚠️ THE SAME SEED
    EITHER WAY, AND THE INLINE PATH GETS COPIES OF ITS ARGUMENTS AS THE WORKER DOES, so the two give the same play: the
    worker is a place to compute, never a different model.
  - `drive(coro)` runs a game's coroutine inside a greenlet. The resolver is reached from SYNC code -- 74 play-call
    sites, every kick, the conversions, the returns -- with no `await` anywhere near it, so a call site cannot await the
    worker. Inside a driven game it does not need to: `onField` switches out to the driver with the request, the driver
    awaits the worker on the loop (other games and the API run meanwhile), and switches back in with the answer. One
    thread throughout, so a game is never touched by two things at once.

`FLOOS_PHYSICS_WORKERS` sets the pool size (default 1, the 2-core plan: the API on one core, the field on the other);
0 computes inline. Without `greenlet`, or with a pool that keeps failing, it computes inline, which is slower for the
loop and identical in result.
"""
import asyncio
import contextvars
import copy
import logging
import os
import random
import weakref

try:
    import greenlet as _greenlet
except Exception:                       # pragma: no cover - the dependency is in requirements.txt
    _greenlet = None

log = logging.getLogger(__name__)

DEFAULT_WORKERS = 1
_STATE = {'pool': None, 'failures': 0}
MAX_POOL_FAILURES = 3                   # a pool that breaks this often stays off; the field runs inline from then on
_DRIVEN = weakref.WeakSet()             # the greenlets running a driven game
# ⚠️ THE FILM (owner, 2026-11-27, `film_live`): a game that wants its plays taped hands `drive` a sink, which gets every
# field simulation's tape as it comes back. Keyed by the game's greenlet when driven, by its asyncio task's context inline.
_SINKS = weakref.WeakKeyDictionary()
_SINK_CTX = contextvars.ContextVar('floos_film_sink', default=None)


def workerCount() -> int:
    try:
        return max(0, int(os.environ.get('FLOOS_PHYSICS_WORKERS', DEFAULT_WORKERS)))
    except ValueError:
        return DEFAULT_WORKERS


def _warm():
    """Import the field once per worker, so the first play does not pay for it."""
    import initiative, fieldgoal, punt, kickoff   # noqa: F401


def _run(module, name, seed, args, kw):
    """One field simulation: `module.name(*args, rng=Random(seed), **kw)`. Runs in a worker or inline."""
    import importlib
    fn = getattr(importlib.import_module(module), name)
    return fn(*args, rng=random.Random(seed), **kw)


def _runTaped(module, name, seed, args, kw):
    """`_run` with the film's tape on (`film_live.tapeRun`): (result, tape). Runs in a worker or inline."""
    import film_live
    return film_live.tapeRun(module, name, seed, args, kw)


def _sinkHere(here):
    if here is not None and here in _DRIVEN:
        return _SINKS.get(here)
    return _SINK_CTX.get()


def _pool():
    if _STATE['pool'] is None and _greenlet is not None and workerCount() > 0 \
            and _STATE['failures'] < MAX_POOL_FAILURES:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        # spawn, never fork: the API process holds a database session, sockets and a running loop
        _STATE['pool'] = ProcessPoolExecutor(max_workers=workerCount(), initializer=_warm,
                                             mp_context=multiprocessing.get_context('spawn'))
    return _STATE['pool']


def _broken(exc):
    _STATE['failures'] += 1
    log.error('physics worker pool failed (%s, %d of %d); this play runs inline', exc, _STATE['failures'],
              MAX_POOL_FAILURES)
    pool, _STATE['pool'] = _STATE['pool'], None
    if pool is not None:
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass


def onField(module, name, rng, *args, **kw):
    """Run the field simulation `module.name` with a seed drawn from `rng`: in the worker when this is a driven game,
    inline otherwise. Exceptions from the simulation itself propagate either way."""
    from concurrent.futures.process import BrokenProcessPool
    seed = rng.getrandbits(62)
    here = _greenlet.getcurrent() if _greenlet is not None else None
    sink = _sinkHere(here)
    fn = _runTaped if sink is not None else _run

    def done(val):
        if sink is None:
            return val
        result, tape = val
        if tape is not None:
            try:
                sink(name, args, kw, result, tape)
            except Exception:           # the film must never cost the play
                log.exception('film: the tape of %s.%s was dropped', module, name)
        return result
    if here is not None and here in _DRIVEN:
        pool = _pool()
        if pool is not None:
            try:
                fut = pool.submit(fn, module, name, seed, args, kw)
            except (BrokenProcessPool, RuntimeError) as e:
                _broken(e)
            else:
                ok, val = here.parent.switch(('ask', fut))
                if ok:
                    return done(val)
                if not isinstance(val, BrokenProcessPool):
                    raise val
                _broken(val)
    return done(fn(module, name, seed, copy.deepcopy(args), copy.deepcopy(kw)))


def driven() -> bool:
    """Is this code running inside a game `drive` is stepping (so sync code can wait on the loop, `waitHere`)?"""
    here = _greenlet.getcurrent() if _greenlet is not None else None
    return here is not None and here in _DRIVEN


def waitHere(coro) -> bool:
    """Await `coro` on the loop from SYNC code inside a driven game, the way `onField` awaits the worker: the game switches
    out to its driver, other games and the API run meanwhile, and it switches back when `coro` is done. False (and `coro`
    closed, not run) outside a driven game, where sync code cannot wait.

    ⚠️ THE GAP BETWEEN PLAYS (owner, 2026-11-28, `Game._filmGap`): the broadcast's gap waits once the clock between plays is
    decided -- the timeouts and the huddle, which happen in the play call -- and before the snap is played."""
    if not driven():
        coro.close()
        return False
    ok, val = _greenlet.getcurrent().parent.switch(('ask', asyncio.ensure_future(coro)))
    if not ok:
        raise val
    return True


def _steps(coro):
    """The game's coroutine, stepped inside its own greenlet: every value it yields to the loop goes out to the driver,
    and the driver's answer comes back in."""
    parent = _greenlet.getcurrent().parent
    how, arg = 'send', None
    while True:
        try:
            out = coro.send(arg) if how == 'send' else coro.throw(arg)
        except StopIteration as e:
            return ('return', e.value)
        except BaseException as e:      # noqa: B902 - handed to the driver, which re-raises it
            return ('raise', e)
        how, arg = parent.switch(('yield', out))


async def drive(coro, sink=None):
    """Await `coro` (a game) so the field simulations inside it run in the worker. Plain `await` when there is no
    greenlet or no pool, which is the same game computed inline. `sink(name, args, kw, result, tape)`, when given, gets
    every field simulation's film (`film_live`)."""
    if _greenlet is None or _pool() is None:
        token = _SINK_CTX.set(sink)
        try:
            return await coro
        finally:
            _SINK_CTX.reset(token)
    child = _greenlet.greenlet(_steps)
    _DRIVEN.add(child)
    if sink is not None:
        _SINKS[child] = sink
    msg = child.switch(coro)
    while True:
        kind, val = msg
        if kind == 'ask':               # a field simulation, running in the worker
            try:
                ans = (True, await asyncio.wrap_future(val))
            except BaseException as e:  # noqa: B902 - the play sees it (a cancel, a broken pool, a model error)
                ans = (False, e)
            msg = child.switch(ans)
        elif kind == 'yield':           # the game awaiting something on the loop, as a Task would see it
            try:
                if val is None:
                    await asyncio.sleep(0)
                else:
                    val._asyncio_future_blocking = False
                    await asyncio.wait({val})
                ans = ('send', None)
            except BaseException as e:  # noqa: B902 - our own cancellation: pass it into the game
                if val is not None:
                    val.cancel()
                ans = ('throw', e)
            msg = child.switch(ans)
        elif kind == 'return':
            return val
        else:
            raise val
