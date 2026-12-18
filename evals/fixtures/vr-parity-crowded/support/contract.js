const WAIVED = ['internal', 'legacy', 'id'];

export function isWaived(operation) {
  return WAIVED.some((entry) => operation.includes(entry));
}

export function checkResponse(operation, body, validate) {
  try {
    const parsed = JSON.parse(body);
    const problems = validate(operation, parsed);
    return { ok: problems.length === 0, problems };
  } catch (err) {
    return { ok: false, problems: ['response is not JSON'] };
  }
}
