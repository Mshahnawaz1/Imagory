// Renders public/apple-touch-icon.png (180x180) and public/favicon-48.png from the mark.
// Usage: node scripts/make-icons.mjs   (from the frontend/ folder)
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const out = (name) => fileURLToPath(new URL(`../public/${name}`, import.meta.url));

// The mark on a 32-unit grid (same shapes as public/favicon.svg), on a full-bleed forest square.
const mark = (size) => `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="3 3 26 26">
  <rect x="3" y="3" width="26" height="26" fill="#10291F"/>
  <rect x="11" y="9.5" width="6" height="5" fill="#BFE24B"/>
  <path d="M11 17h6v8h-6z" fill="#F7F5EF"/>
</svg>`;

await sharp(Buffer.from(mark(180))).png().toFile(out("apple-touch-icon.png"));
await sharp(Buffer.from(mark(48))).png().toFile(out("favicon-48.png"));
console.log("wrote apple-touch-icon.png and favicon-48.png");
