// Dredd builds one transaction per documented status. It cannot craft the
// request that provokes a 4xx, so only the success transactions run.
const hooks = require('hooks');
hooks.beforeEach((transaction, done) => {
  if (!/^2\d\d$/.test(String(transaction.expected.statusCode))) {
    transaction.skip = true;
  }
  done();
});
