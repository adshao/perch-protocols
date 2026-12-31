# SPDX-License-Identifier: Apache-2.0
"""Guesses about the runs of the MonoCooler, by the names of its functions and places in the deployed bytecode, so that they need not
be searched for each time. Nobody has to trust them: with a wrong one the proof doesn't go through."""

FREE = "reply 0 64"


def least(i, n):
    """That a word on the stack is no less than this."""
    return (f"duo 16 (got {i}) (num {n})", 0)


def most(i, n):
    """That it is no more than this."""
    return (f"duo 17 (got {i}) (num {n})", 0)


# What else the posts of these functions may say. Where a list of delegations is written to memory, word by word, that is always
# behind the first 100 bytes of what is to be sent.
BEHIND = [(f"duo 16 (got 3) (duo 1 (num {n}) (reply 0 64))", 0) for n in (4, 100)] + [("duo 17 (duo 1 (num 4) (reply 0 64)) (got 3)", 0), least(3, 228)]
# Where free memory begins isn't far off.
NEAR = [(f"duo 17 (reply 0 64) (num {2**n - 1})", 0) for n in (44, 46)]
WITHIN = [x for i in range(2, 18) for x in (least(i, 128), most(i, 0x7FFFFFFFFFF))]
MORE = {
    "addCollateral": BEHIND + NEAR,
    "withdrawCollateral": BEHIND + NEAR,
    "applyDelegations": BEHIND + NEAR,
    "batchLiquidate": WITHIN,
    "configureDependencies": WITHIN,
}
# The first four bytes of what is to be sent say which function is called.
MEMORY = {name: [(4, FREE, 0)] for name in ("addCollateral", "withdrawCollateral", "applyDelegations")}
# The runs of these are cut only where a loop begins.
ONLY_LOOPS = ["batchLiquidate", "applyUnhealthyDelegations"]

# What is true at some posts: that a word on the stack is where the number of the address in another word is kept, that its low half
# is what storage has where another word says, and that it is the address of DLGTE.
TRUTHS = {
    "addCollateral": {21959: ["to_safe 13"]},
    "applyDelegations": {21959: ["to_safe 13"]},
    "borrow": {11808: ["at_entry 4 8"]},
    "withdrawCollateral": {21959: ["to_safe 13", "at_entry 17 23", "reads 16 17"], 5458: ["at_entry 3 9", "reads 2 3"]},
}
# Which word on the stack is collateral that was taken from accounts already, but not yet from the total.
WAYS = {"batchLiquidate": {8201: 7}}
# Where the address is that the call names.
NAMES = {"withdrawCollateral": {5458: 9, 21959: 23}}
