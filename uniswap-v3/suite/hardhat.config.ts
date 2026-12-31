// SPDX-License-Identifier: GPL-2.0-or-later
// Hardhat's own chain of 2021 doesn't have today's instructions, so the tests run on anvil. Hardhat's chain gave an
// error for a transaction that fails, and the tests compare its text. Anvil gives none, so this asks first.
import '@nomiclabs/hardhat-ethers'
import '@nomiclabs/hardhat-waffle'
import { extendEnvironment } from 'hardhat/config'

function reason(data: unknown): string {
  if (typeof data !== 'string' || !data.startsWith('0x08c379a0')) return 'without a reason'
  const bytes = Buffer.from(data.slice(10), 'hex')
  return bytes.slice(64, 64 + bytes.readUInt32BE(60)).toString()
}

extendEnvironment((hre) => {
  const provider: any = hre.network.provider
  const send = provider.send.bind(provider)
  provider.send = async (method: string, params: any[] = []) => {
    if (method !== 'eth_sendTransaction') return send(method, params)
    try {
      await send('eth_call', [params[0], 'latest'])
    } catch (error) {
      throw new Error(`VM Exception while processing transaction: revert ${reason((error as any).data)}`)
    }
    const hash = await send(method, params)
    // Anvil may answer before the block is there.
    while (!(await send('eth_getTransactionReceipt', [hash]))) await new Promise((done) => setTimeout(done, 5))
    return hash
  }
})

export default {
  solidity: '0.7.6',
  defaultNetwork: 'anvil',
  networks: { anvil: { url: `http://127.0.0.1:${process.env.PORT}`, timeout: 100000, gas: 30000000 } },
  mocha: { timeout: 100000, reporter: 'json' },
}
