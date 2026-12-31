// SPDX-License-Identifier: GPL-3.0-or-later
// The original's tests run on ganache of 2020, which doesn't have today's instructions. This has them run on anvil,
// whose port is in PORT. Unlike ganache, anvil gives no error for a transaction that fails, so this does.
const http = require('http')
const Module = require('module')

const here = Module.createRequire(process.cwd() + '/')
const { Web3Provider } = here('ethers/providers')
const { Wallet, utils } = here('ethers')
const { defaultAccounts } = here('@ethereum-waffle/provider')
const waffle = here('ethereum-waffle')

let count = 0
function ask(method, params) {
  return new Promise((resolve, reject) => {
    const body = JSON.stringify({ jsonrpc: '2.0', id: ++count, method, params })
    const options = { port: process.env.PORT, method: 'POST', headers: { 'Content-Type': 'application/json' } }
    const request = http.request(options, response => {
      let text = ''
      response.on('data', part => (text += part))
      response.on('end', () => {
        const { error, result } = JSON.parse(text)
        error ? reject(new Error(error.message)) : resolve(result)
      })
    })
    request.on('error', reject)
    request.end(body)
  })
}

async function send(method, params) {
  // Ganache's next block has the time of the last one, and anvil's a later one.
  if (method === 'evm_mine') return ask('evm_setNextBlockTimestamp', params)
  const result = await ask(method, params)
  if (method === 'eth_sendRawTransaction') {
    let receipt = null
    while (!receipt) receipt = await ask('eth_getTransactionReceipt', [result])
    if (receipt.status === '0x0') {
      const { from, to, value, input } = await ask('eth_getTransactionByHash', [result])
      await ask('eth_call', [{ from, to, value, data: input }, 'latest'])
      throw new Error('revert, but not when asked again')
    }
  }
  return result
}

class Provider extends Web3Provider {
  constructor() {
    super({
      sendAsync: ({ id, method, params }, done) =>
        send(method, params).then(result => done(null, { jsonrpc: '2.0', id, result }), done)
    })
  }

  getWallets() {
    return defaultAccounts.map(({ secretKey }) => new Wallet(secretKey, this))
  }
}

before(async () => {
  for (const { secretKey } of defaultAccounts) {
    await ask('anvil_setBalance', [utils.computeAddress(secretKey), '0x' + (10n ** 34n).toString(16)])
  }
})

// Without a constructor of its own, the test's token is a pair that is given its supply here.
async function deployContract(wallet, json, args = [], options = {}) {
  if (!json.supply) return waffle.deployContract(wallet, json, args, options)
  const token = await waffle.deployContract(wallet, json, [], options)
  const word = x => utils.hexZeroPad(utils.hexlify(x), 32)
  const held = utils.keccak256(utils.defaultAbiCoder.encode(['address', 'uint256'], [wallet.address, 1]))
  for (const slot of [word(0), held]) await ask('anvil_setStorageAt', [token.address, slot, word(args[0])])
  return token
}

const load = Module._load
Module._load = function (name, ...rest) {
  if (name === 'ethereum-waffle') return { ...waffle, MockProvider: Provider, deployContract }
  return load.call(this, name, ...rest)
}
