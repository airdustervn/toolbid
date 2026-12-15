"""Tự bấm "Đồng ý" trên hộp thoại xác nhận GIẢM GIÁ của muasamcong (người dùng bật trong Tool Bid).

Chỉ bấm khi hộp thoại đang hiện nói về giảm giá và không nhắc tới nộp hồ sơ, ký số, chào giá, xóa/hủy/rút.
Mọi hộp thoại khác để người dùng tự xử lý.
"""
import re

_NUT = ("Đồng ý", "Xác nhận", "Có", "OK")
_JS = r"""(nut) => {
  const vis = e => { if (!e || !e.offsetParent) return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const hop = e => { for (let x = e.parentElement; x && x !== document.body; x = x.parentElement) {
      const c = (typeof x.className === 'string' ? x.className : '') + ' ' + (x.getAttribute('role') || '');
      if (/modal|dialog|popup|swal|confirm|alert/i.test(c)) return x; } return null; };
  for (const b of document.querySelectorAll('button,a.btn,[role=button]')) {
    if (!vis(b) || b.disabled) continue;
    const t = (b.innerText || '').trim();
    if (!nut.includes(t)) continue;
    const h = hop(b); if (!h) continue;
    let text = h.innerText || '';   // bỏ chữ trên các nút (Hủy, Đóng...) để chỉ xét nội dung câu hỏi
    h.querySelectorAll('button,a.btn,[role=button]').forEach(x => { const bt = (x.innerText || '').trim(); if (bt) text = text.split(bt).join(' '); });
    text = text.replace(/\s+/g, ' ').trim();
    return {text, nut: t, id: Array.from(document.querySelectorAll('button,a.btn,[role=button]')).indexOf(b)};
  }
  return null;
}"""
_CO = re.compile(r"giảm\s*giá", re.I)
_CAM = re.compile(r"nộp|ký số|ky so|lập e-?hsdt|chào giá|xóa|xoá|hủy|huỷ|rút|thu hồi|đăng xuất", re.I)


def hop_le(text):
    return bool(text and _CO.search(text) and not _CAM.search(text))


def thu_bam(page):
    """Nếu tab đang hiện hộp thoại xác nhận giảm giá thì bấm Đồng ý. Trả về nội dung hộp thoại đã bấm, hoặc None."""
    o = page.evaluate(_JS, list(_NUT))
    if not o or not hop_le(o["text"]):
        return None
    page.evaluate("i => Array.from(document.querySelectorAll('button,a.btn,[role=button]'))[i].click()", o["id"])
    return o["text"][:160]
