// SPDX-License-Identifier: MIT
import { extendEnvironment, subtask } from 'hardhat/config';
import { createProvider } from 'hardhat/internal/core/providers/construction';
import { TASK_COMPILE_SOLIDITY_GET_SOLC_BUILD } from 'hardhat/builtin-tasks/task-names';

const GAS = 30000000;

// The compiler on this machine, so that Hardhat downloads none.
subtask(TASK_COMPILE_SOLIDITY_GET_SOLC_BUILD, async ({ solcVersion }: { solcVersion: string }) => {
  if (solcVersion !== '0.8.10') throw new Error(`no solc ${solcVersion}`);
  return {
    compilerPath: process.env.SOLC,
    isSolcJs: false,
    version: solcVersion,
    longVersion: '0.8.10+commit.fc410830',
  };
});

// Hardhat's own chain of 2022 doesn't have today's instructions, so the tests run on anvil. Hardhat's chain gives an
// error for a transaction that fails, and anvil gives none, so this makes one from the trace. Every block is a second
// later than the last one, or as much more as a test asked for, so that the interest is the same in every run. And
// transactions that wait for a block share it with the next one, where anvil would give each its own.
extendEnvironment((hre) => {
  const { HARDHAT_CHAINID } = require('./helpers/constants');
  const { accounts } = require('./test-wallets.js');
  const { Wallet } = require('ethers');
  if (!process.env.PORT) return;
  const addresses = accounts.map((a: { secretKey: string }) => new Wallet(a.secretKey).address.toLowerCase());
  const settings: any = {
    url: `http://127.0.0.1:${process.env.PORT}`,
    chainId: HARDHAT_CHAINID,
    accounts: 'remote',
    gas: GAS,
    gasPrice: 8000000000,
    gasMultiplier: 1,
    timeout: 100000,
    httpHeaders: {},
  };
  const provider: any = createProvider('anvil', settings);
  const request = provider.request.bind(provider);
  let ready: Promise<unknown> | undefined;
  let mines = true;
  let waiting = false;
  let later = 1;
  let chosen = false;
  const tick = async () => {
    if (!chosen) {
      const last = await request({ method: 'eth_getBlockByNumber', params: ['latest', false] });
      await request({ method: 'evm_setNextBlockTimestamp', params: [Number(last.timestamp) + later] });
    }
    [later, chosen] = [1, false];
  };
  provider.request = async ({ method, params = [] }: { method: string; params?: any[] }) => {
    ready ??= Promise.all(accounts.map((a: { balance: string }, i: number) =>
      request({ method: 'anvil_setBalance', params: [addresses[i], `0x${BigInt(a.balance).toString(16)}`] })));
    await ready;
    if (method === 'eth_accounts') return addresses;
    if (method === 'eth_estimateGas') return `0x${GAS.toString(16)}`;
    // Hardhat asks its own chain for this at the end.
    if (method === 'hardhat_getStackTraceFailuresCount') return 0;
    if (method === 'evm_setAutomine') {
      mines = params[0];
      if (mines && waiting) return true;
    }
    if (method === 'evm_increaseTime') return (later += Number(params[0]));
    if (method === 'evm_setNextBlockTimestamp') chosen = true;
    if ((method === 'eth_sendTransaction' && mines) || (method === 'evm_mine' && !params.length)) await tick();
    const result = await request({ method, params });
    if (method === 'eth_sendTransaction' && !mines) waiting = true;
    if (waiting && mines && (method === 'eth_sendTransaction' || method === 'evm_mine')) {
      if (method === 'eth_sendTransaction') await request({ method: 'evm_mine' });
      await request({ method: 'evm_setAutomine', params: [true] });
      waiting = false;
    }
    if (method !== 'eth_sendTransaction' || !mines) return result;
    let receipt;
    // Anvil may answer before the block is there.
    while (!(receipt = await request({ method: 'eth_getTransactionReceipt', params: [result] }))) {
      await new Promise((done) => setTimeout(done, 5));
    }
    if (receipt.status !== '0x1') {
      const trace = await request({ method: 'debug_traceTransaction', params: [result, { tracer: 'callTracer' }] });
      const error: any = new Error(`VM Exception while processing transaction: ${trace.error}`);
      error.data = trace.output ?? '0x';
      throw error;
    }
    return result;
  };
  provider.send = (method: string, params?: any[]) => provider.request({ method, params });
  hre.network.provider = provider;
});
