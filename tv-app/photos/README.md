# photos/

Drop your dog photos here (`.jpg`, `.png`, `.gif`, `.webp`).

Then regenerate the list the app reads:

```powershell
node ..\scripts\make-photo-manifest.js      # from the photos/ folder
# or, from tv-app/:  node scripts/make-photo-manifest.js
```

- The two `sample-*.png` files are placeholders — delete them once you add real photos.
- Filenames become the on-screen caption (so `rex-at-the-beach.jpg` → "rex at the beach").
  To caption every slide the same instead: `DOG_NAME="Rex" node scripts/make-photo-manifest.js`.
- Photos are bundled **inside** the app package, so they live on the TV with no network needed.
- Any resolution works; the frame contains the photo and fills the sides with a blurred copy.
