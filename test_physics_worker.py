"""The field off the event loop (`physics_worker`): a play computed in the worker is the play computed inline, and a
driven game behaves like any other coroutine -- it awaits, returns, raises and is cancelled as a Task would be."""
import asyncio
import logging
import os
import random
import unittest

logging.disable(logging.CRITICAL)

import physics_worker as PW


def _carry():
    import realrun_check as RN
    return RN.carry(random.Random(3))


def _ask(results, seed):
    """Sync code, as the resolver is: one run on the field."""
    off, dfn = _carry()
    results.append(PW.onField('initiative', 'resolveRun', random.Random(seed), off, dfn, gap='B-right',
                              concept='inside', yardsToEndzone=60.0, hashY=0.0))


class TheWorkerIsAPlaceNotAModel(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.get('FLOOS_PHYSICS_WORKERS')
        os.environ['FLOOS_PHYSICS_WORKERS'] = '1'

    def tearDown(self):
        if self._env is None:
            os.environ.pop('FLOOS_PHYSICS_WORKERS', None)
        else:
            os.environ['FLOOS_PHYSICS_WORKERS'] = self._env

    def testAPlayInTheWorkerIsThePlayInline(self):
        inline = []
        for seed in (1, 2, 3):
            _ask(inline, seed)                       # not a driven game: computed here

        async def game():
            out = []
            for seed in (1, 2, 3):
                _ask(out, seed)
                await asyncio.sleep(0)
            return out
        submitted = []
        pool = PW._pool()
        real = pool.submit
        pool.submit = lambda *a, **k: (submitted.append(a[2]), real(*a, **k))[1]
        try:
            driven = asyncio.run(PW.drive(game()))
        finally:
            pool.submit = real
        self.assertEqual(len(submitted), 3, 'the driven game did not use the worker')
        self.assertEqual([r['yards'] for r in driven], [r['yards'] for r in inline])
        self.assertEqual(driven, inline)

    def testADrivenGameAwaitsReturnsAndRaisesLikeATask(self):
        async def sleeper():
            await asyncio.sleep(0.01)
            await asyncio.sleep(0)
            fut = asyncio.get_running_loop().create_future()
            asyncio.get_running_loop().call_later(0.01, fut.set_result, 7)
            return (await fut) + 1
        self.assertEqual(asyncio.run(PW.drive(sleeper())), 8)

        async def boom():
            await asyncio.sleep(0)
            raise KeyError('x')
        with self.assertRaises(KeyError):
            asyncio.run(PW.drive(boom()))

    def testACancelledGameIsCancelled(self):
        seen = []

        async def long():
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                seen.append('cancelled inside')
                raise

        async def main():
            t = asyncio.ensure_future(PW.drive(long()))
            await asyncio.sleep(0.05)
            t.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await t
        asyncio.run(main())
        self.assertEqual(seen, ['cancelled inside'])


if __name__ == '__main__':
    unittest.main()
