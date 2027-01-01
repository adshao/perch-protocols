# What Uniswap v4's manager owes, it has

The first rule ([Settling.antt](../rule/src/Settling.antt)) says that nobody owes the manager anything once it is locked. It doesn't
say that a debt is the right one. This second rule does, for the manager's funds: whatever a call does, the manager never has
less of a currency than it owes, if it had that before.

```sh
export V4_CORE=path/to/v4-core SOLMATE=path/to/solmate
python3 uniswap-v4/amounts/amounts.py original            # prove it of the original's bytecode, with both kernels
python3 uniswap-v4/amounts/amounts.py look FUNCTION...    # only ask whether all is booked in some functions
python3 uniswap-v4/amounts/amounts.py plant [NUMBER...]   # plant mistakes, one at a time, with a control
python3 uniswap-v4/amounts/amounts.py example             # worlds in which all holds that is asked of others, and in which the exception is false
python3 uniswap-v4/amounts/attack.py                      # calls that make use of the mistakes, which needs z3 and forge
```

## What it says

Take any currency below 2^160, ether being 0. The manager owes in it

- to each address its delta, as a number with a sign, for all 2^160 addresses,
- all claims to it (`balanceOf` of ERC-6909), for all 2^160 owners,
- `theirs`, which is what the pools and the fees need. It is a number that the rule knows nothing of.

`Funded` says that the manager has at least all this, less any fixed number. And if `sync` noted this currency, then the noted
reserves are at least as much too. The theorem `funded` (made by [amounts.py](amounts.py)): if this is so when a call begins, with the ether
that came with it on top, then it is so when the call ends without being undone, unless one of these is so of Keccak:

- two different inputs have the same or almost the same hash, of which one is of `inputs` and the other of `inputs` or `Everybody`,
- or an input of one of these has a hash that is almost one of eight numbers.

`inputs` is what this very run hashes: the 24 data listed in `desk`, with the values that they have where the run comes.
`Everybody` in [Funds.antt](rule/src/Funds.antt) has three inputs for each address below 2^160, all for the one currency that is asked
about: that of its delta, that of its claims, and that of its claims to this currency. The third has the hash of the second in it, as
`balanceOf` is a mapping in a mapping. These are at most 3 * 2^160, and of two that clash one is always of `inputs`. So the
exception isn't always true: `odd2` in [Apart.antt](rule/src/Apart.antt) proves of an example that it is false there, and `funded2`
that the rule's other side is what is left.

As the fixed number may be any, this also says that no call makes what the manager has less what it owes any smaller.
The theorem `transaction` puts it together with the first rule, for a whole transaction that is one such call: if transient storage
is blank before and each delta in the currency is zero after, then the manager has all claims and `theirs` after, less no more
than it lacked before, with the same exception. That each delta is zero after is a premise here. The first rule proves it, but nothing
joins the two yet.

The theorem leaves out `swap`, `modifyLiquidity`, `donate`, `collectProtocolFees` and `initialize`, and lists them. While another
contract is called back it may call these too. It is an assumption, not proved here, that they keep `Funded`.

## What is asked of others

`Keep_funds` in [Booking.antt](rule/src/Booking.antt), for the currency in question:

1. If `balanceOf(manager)` of a token succeeds with 32 bytes or more, it says what the manager has.
2. Sending ether without data takes no more than that ether away, with all that happens meanwhile.
3. `transfer` of an amount takes no more than that away, even if it fails, and nothing of any other currency.
4. The callback of `unlock` takes nothing away. Calls of the manager from within are what the theorem is about.

So a token is not covered if it takes a fee from the sender on top of the amount, if balances can fall by themselves, or if it is
the same money as another currency, such as a token with two addresses or one for the chain's own ether. One that takes its fee
from what arrives is covered, since `settle` counts what came. `Example.antt` shows a world with a token in which all four are so.

## Results

- Both kernels accept `funded` and `transaction` for the original's 24,009 bytes, without holes or axioms: 33 legs, 30 s on a busy
  machine, besides the time for waiting. Without an input that `desk` has to list, the proof is refused.
- `planted.py` has 15 mistakes in take, settle, settleFor, sync, clear, mint, burn and transfer. All are refused, and the
  unchanged source isn't, in these functions (140 s for all, in three parts).
- `attack.py` finds calls that break the rule for 6 of the 6 mistakes that it can look at (7 and 10 to 14). Foundry confirms
  each, and the same calls break nothing in the original. Two of them, 10 and 14, begin in a state that isn't shown to be
  reachable. In the original it finds none, which proves nothing. It can't see payments or notes of tokens, so it isn't of use
  for mistakes 0 to 6, 8 and 9.

## What it doesn't say

- Whose delta changes. A `take` that charged somebody else would pass.
- That a user gets all they should. The manager may keep too much, such as when nobody called `sync` before paying.
- Anything about the amounts in swaps or in liquidity, or that `theirs` is what the pools need.
- Anything about gas, or that a call succeeds.
