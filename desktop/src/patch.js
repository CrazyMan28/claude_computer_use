// A run's changes, for reading in the app and for saving as a file.

const SHOWN = 200_000;

export function patchFile(project, run) {
  const name = String(project ?? '').replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);
  return `${name || 'changes'}-${run}.patch`;
}

export function patchText(data) {
  const text = data.toString('utf8');
  return { text: text.slice(0, SHOWN), cut: text.length > SHOWN };
}
