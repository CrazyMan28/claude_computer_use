// Says that a request arrived: who and what, never the message or arguments.

export function createNotifier({ title, show }) {
  let seen = new Set();
  return {
    update(state) {
      const fresh = state.requests.filter((r) => !seen.has(r.id) && r.actor !== 'desktop');
      seen = new Set(state.requests.map((r) => r.id));
      if (fresh.length > 3) show({ title: `${fresh.length} requests are waiting`, body: 'Approve on your phone, or deny them here.' });
      else fresh.forEach((r) => show({ title: title(state, r), body: 'Approve on your phone, or deny it here.' }));
    },
  };
}
