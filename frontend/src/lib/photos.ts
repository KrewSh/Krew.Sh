// Licensed bakery photos in public/photos (credits and licence: public/photos/CREDITS.md).
export const PHOTOS = {
  loaves: "/photos/bakery-loaves.jpg",
  christmas: "/photos/christmas-gingerbread.jpg",
} as const;

const PRODUCT_PHOTO: Record<string, string> = {
  "WW-LOAF": "/photos/wholewheat.jpg",
  "WH-LOAF": "/photos/white-loaf.jpg",
  "SD-LOAF": "/photos/sourdough.jpg",
  CROIS: "/photos/croissant.jpg",
  "DIN-ROLL": "/photos/rolls.jpg",
  "RYE-ROLL": "/photos/rye-seeded.jpg",
  "NUT-ROLL": "/photos/rolls.jpg",
};
const CATEGORY_PHOTO: Record<string, string> = { pastry: "/photos/croissant.jpg", roll: "/photos/rolls.jpg", loaf: "/photos/sourdough.jpg" };

export const productPhoto = (sku?: string, category?: string) => (sku && PRODUCT_PHOTO[sku]) || (category && CATEGORY_PHOTO[category]) || "/photos/sourdough.jpg";
