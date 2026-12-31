# SPDX-License-Identifier: Apache-2.0
"""As much of the rule of `rule/src/Booking.antt` as `evm/lifter/witness` can look at. It keeps no account of what other contracts
have, such as how much of a token the manager has. So this only says that what the few accounts of a call get, with their claims,
grows by no more than the ether that came with it. It can't find what is wrong with a payment or with what is noted of a token."""

from terms import add, and_, bytes_in, eq, hashed, ite, le, not_, or_

TOP = 1 << 255
# Which argument is the currency, and which are accounts, besides the one who calls.
SHAPES = {"mint": (1, [0]), "burn": (1, [0]), "clear": (0, []), "transfer": (1, [0]), "transferFrom": (2, [0, 1]), "settle": (None, []), "settleFor": (None, [0])}
LOW = (1 << 160) - 1


def entry(a, b):
    return hashed([*bytes_in(a), *bytes_in(b)])


class Amounts:
    STATEMENT = "What the accounts of a call get, with their claims, grows by no more than the ether that came with the call."

    def __init__(self, currency, claims):
        self.currency, self.claims = currency, claims

    def before(self, s, call=None):
        if call is None or call.name not in SHAPES:
            return True
        # Ether is what is settled if nothing else is noted. No sum here goes over the edge.
        money, whose = self.who(call)
        some = [le(s.storage(self.claim(a, money)), 1 << 200) for a in whose]
        some += [le(add(s.transient(entry(a, money)), 1 << 200), 1 << 201) for a in whose]
        return and_(*some, *([eq(s.transient(self.currency), 0)] if SHAPES[call.name][0] is None else [le(money, LOW)]), *(le(a, LOW) for a in whose))

    def who(self, call):
        place, whose = SHAPES[call.name]
        return 0 if place is None else call.args[place], [call.caller, *(call.args[i] for i in whose)]

    def claim(self, a, money):
        return entry(money, entry(a, self.claims))

    def total(self, s, call):
        money, whose = self.who(call)
        out, seen = 0, []
        for a in whose:
            this = add(add(s.transient(entry(a, money)), 1 << 200), s.storage(self.claim(a, money)))
            out = add(out, ite(or_(*(eq(a, b) for b in seen)), 0, this) if seen else this)
            seen.append(a)
        return out

    def after(self, s, t, call=None):
        if call is None or call.name not in SHAPES:
            return True
        # A claim that went below zero is a huge one, and would only seem to make the sum smaller.
        money, whose = self.who(call)
        return and_(*(le(t.storage(self.claim(a, money)), 1 << 201) for a in whose), le(self.total(t, call), add(self.total(s, call), call.value if SHAPES[call.name][0] is None else 0)))
