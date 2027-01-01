# SPDX-License-Identifier: Apache-2.0
"""The rule of `rule/src/Settling.antt`: what it takes for granted before a call and what it says after. Each word is an int, or
one that isn't known yet, and so is a truth. So this is all that is asked of a rule."""

from terms import and_, eq, implies

STATEMENT = "The counter is right, the lock is as before, and while it is locked no debt is open."


class Settling:
    STATEMENT = STATEMENT

    def __init__(self, count, lock, others):
        self.count, self.lock, self.special = count, lock, (count, lock, *others)

    def before(self, s, call=None):
        open_ = s.count("transient", self.special)
        return and_(eq(s.transient(self.count), open_), implies(eq(s.transient(self.lock), 0), eq(open_, 0)))

    def after(self, s, t, call=None):
        return and_(self.before(t), eq(t.transient(self.lock), s.transient(self.lock)))
