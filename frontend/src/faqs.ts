import { release } from "./site";

// Home page FAQ. Used by the page and by its FAQPage JSON-LD, so both always match.
export const homeFaqs: { q: string; a: string }[] = [
  {
    q: "Can I organize photos offline with Imagory?",
    a: "Yes. The app makes no network connections: no telemetry, no accounts, no update checks. Your photos, the database, the thumbnails and the logs all stay on your computer.",
  },
  {
    q: "Does Imagory change my photos?",
    a: "Browsing reads your folders. Editing saves a new copy. Takeout cleanup writes a separate organized folder. Move to trash moves the selected files after confirmation. Open Trash to restore files with a saved source path.",
  },
  {
    q: "Does it work with Takeout zips?",
    a: "Extract all Takeout ZIP files into one folder, then add that folder as a source. Imagory reads the photos and their matching JSON files locally.",
  },
  {
    q: "Why does Windows warn me about it?",
    a: "Imagory releases are not code-signed, so Windows SmartScreen may say “Windows protected your PC”. Check the release source and compare the file checksum before running it. Some antivirus tools also flag unsigned single-file programs. You can build it yourself from source instead.",
  },
  {
    q: "Where is my library stored?",
    a: "Choose your data folder at first launch. Imagory suggests Documents\\Imagory on Windows and ~/Imagory on Linux. Back up that folder and your source photos separately.",
  },
  {
    q: "Does it find faces?",
    a: "Yes, from version 1.0.0, with an optional extension of about 90 MB that you install from a file. It runs on your computer only and nothing is uploaded. Without it, the People section uses the names already tagged in Google Photos, read from your Takeout export.",
  },
  {
    q: "How is Imagory different from Immich, PhotoPrism or digiKam?",
    a: "Imagory is a simple desktop app: no server, no Docker and no account, and it reads Google Takeout metadata when you add an export. Immich and PhotoPrism run on a server. digiKam also works as a desktop application. See the comparison page for details.",
  },
  {
    q: "Can I combine several Google Takeout exports?",
    a: "Yes. Imagory can merge exports, for example from more than one Google account, into one tidy folder and library. Duplicates are matched against what is already there, so each photo is kept once. Your original exports are never changed.",
  },
  {
    q: "Is it free?",
    a: `Yes. Since v1.0.0, Imagory is free and open source under ${release.licence}. Earlier releases retain their MIT licence. There is no account and nothing to buy.`,
  },
];
