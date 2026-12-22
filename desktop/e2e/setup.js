// Electron downloads its program the first time it is asked for. Four test workers
// that ask at once overwrite each other's, so it is asked for here, once, before them.
import { createRequire } from 'node:module';

export default () => { createRequire(import.meta.url)('electron'); };
