// Rebuild the offline book from the five CC0 files in lichess-org/chess-openings.
// node frontend/build-openings.mjs /path/to/chess-openings
import { Chess } from 'chess.js';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const book = new Map();
const game = new Chess();
for (const letter of 'abcde') {
  const file = readFileSync(join(process.argv[2], letter + '.tsv'), 'utf8');
  for (const line of file.trim().split(/\r?\n/).slice(1)) {
    const [eco, name, pgn] = line.split('\t');
    game.reset();
    let key;
    for (const san of pgn.replace(/\d+\./g, '').trim().split(/\s+/)) {
      game.move(san);
      // Match transpositions, including whose turn it is, castling and legal en passant.
      key = game.fen().split(' ').slice(0, 4).join(' ');
      if (!book.has(key)) book.set(key, '');
    }
    book.set(key, eco + '\t' + name);
  }
}
const rows = [...book].sort().map(([key, label]) => (label ? key + '\t' + label : key));
writeFileSync(new URL('../assets/chess/openings.tsv', import.meta.url), rows.join('\n') + '\n');
console.log(book.size, 'positions,', rows.filter((r) => r.includes('\t')).length, 'named');
