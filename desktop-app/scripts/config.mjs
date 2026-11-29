// Записывает адрес сервера форума в config.json (он попадает внутрь .exe).
// Использование: SERVER_URL=https://forum.example.com npm run config
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const url = (process.env.SERVER_URL || '').trim().replace(/\/+$/, '');
if (!/^https:\/\/[^\s/]+/.test(url)) {
  console.error('Нужен адрес сервера форума с https://, например SERVER_URL=https://forum.example.com (получено: "' + url + '")');
  process.exit(1);
}
fs.writeFileSync(path.join(here, '..', 'config.json'), JSON.stringify({ url }, null, 2));
console.log('OK: config.json, сервер ' + url);
