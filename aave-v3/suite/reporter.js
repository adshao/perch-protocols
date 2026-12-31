// SPDX-License-Identifier: MIT
// Write each test's title, and its error if it has one, to the file that REPORT names.
const { writeFileSync } = require('fs');

module.exports = function (runner) {
  const tests = [];
  const add = (test, error) => tests.push({ title: test.fullTitle(), error });
  runner.on('pass', (test) => add(test, null));
  runner.on('fail', (test, error) => add(test, String((error && error.message) || error)));
  runner.on('pending', (test) => add(test, 'not run'));
  runner.on('end', () => writeFileSync(process.env.REPORT, JSON.stringify({ planned: runner.total, tests })));
};
