// Lightweight client-side language hint (the backend does the authoritative detection).
const VI_DIACRITICS = /[ăâđêôơưáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]/i;

export function looksVietnamese(text: string): boolean {
  return VI_DIACRITICS.test(text);
}

export const LANG_LABEL: Record<string, string> = {
  auto: "Auto",
  vi: "Tiếng Việt",
  en: "English",
  mixed: "Mixed",
};
