// Home page FAQ. Used by the page and by its FAQPage JSON-LD, so both always match.
export const homeFaqs: { q: string; a: string }[] = [
  {
    q: "Is it really offline?",
    a: "Yes. The app makes no network connections: no telemetry, no accounts, no update checks. Your photos, the database, the thumbnails and the logs all stay on your computer.",
  },
  {
    q: "Does Imagory change my photos?",
    a: "Scans and browsing read your originals. Clean up Takeout writes copies into an output folder you pick. If you confirm Move to trash, the selected items move to the trash folder in your Imagory data folder.",
  },
  {
    q: "Does it work with Takeout zips?",
    a: "Not yet. Extract the zip files first, then add the extracted folder as a source. Zip support is planned.",
  },
  {
    q: "Why does Windows warn me about it?",
    a: "Imagory releases are not code-signed, so Windows SmartScreen may say “Windows protected your PC”. Click More info, then Run anyway. Some antivirus tools also flag unsigned single-file programs. You can build it yourself from source instead.",
  },
  {
    q: "Where is my library stored?",
    a: "In %LOCALAPPDATA%\\Imagory on Windows and ~/.local/share/imagory on Linux. It holds the database, a thumbnail cache you can delete at any time, and the logs.",
  },
  {
    q: "Does it find faces?",
    a: "Yes, from version 1.0.0, with an optional extension of about 90 MB that you install from a file. It runs on your computer only and nothing is uploaded. Without it, the People section uses the names already tagged in Google Photos, read from your Takeout export.",
  },
  {
    q: "How is Imagory different from Immich, PhotoPrism or digiKam?",
    a: "Imagory is a simple desktop app: no server, no Docker and no account, and it reads Google Takeout metadata when you add an export. Those tools do more, such as phone access and smart search, but they need more setup. See the comparison page for details.",
  },
  {
    q: "Can I combine several Google Takeout exports?",
    a: "Yes. Imagory can merge exports, for example from more than one Google account, into one tidy folder and library. Duplicates are matched against what is already there, so each photo is kept once. Your original exports are never changed.",
  },
  {
    q: "Is it free?",
    a: "Yes. Imagory is free and open source under GPLv3 only from v1.0.0. Earlier releases remain under MIT. There is no account and nothing to buy.",
  },
];
