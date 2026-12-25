// Tool Bid – máy chủ bản quyền.
// Công khai:  POST {action:"activate"|"check", key, machine_id, machine_name?, app_version?}
// Quản trị:   POST {action:"admin_*", ...} kèm header x-admin-password
import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2";

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false },
});
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "content-type, x-admin-password, authorization, apikey",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const OFFLINE_DAYS = 7;
const PLANS: Record<string, { name: string; max: number; days: number }> = {
  dung_thu: { name: "Dùng thử", max: 1, days: 14 },
  co_ban: { name: "Cơ bản", max: 1, days: 365 },
  chuyen_nghiep: { name: "Chuyên nghiệp", max: 3, days: 365 },
};

const json = (obj: unknown, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { ...CORS, "Content-Type": "application/json" } });
const b64u = (b: Uint8Array) => btoa(String.fromCharCode(...b)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

let signKey: CryptoKey | null = null;
let cfg: Record<string, string> | null = null;
async function config() {
  if (!cfg) {
    const { data, error } = await db.from("app_config").select("key,value");
    if (error) throw error;
    cfg = Object.fromEntries((data ?? []).map((r) => [r.key, r.value]));
  }
  return cfg!;
}
async function sign(payload: Record<string, unknown>) {
  if (!signKey) {
    const jwk = JSON.parse((await config()).signing_jwk);
    signKey = await crypto.subtle.importKey("jwk", jwk, { name: "Ed25519" }, false, ["sign"]);
  }
  const body = new TextEncoder().encode(JSON.stringify(payload));
  const sig = new Uint8Array(await crypto.subtle.sign({ name: "Ed25519" }, signKey, body));
  return b64u(body) + "." + b64u(sig);
}
async function sha256hex(s: string) {
  const h = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
  return [...h].map((x) => x.toString(16).padStart(2, "0")).join("");
}
function newKey() {
  const A = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const r = crypto.getRandomValues(new Uint8Array(12));
  const s = [...r].map((x) => A[x % A.length]).join("");
  return `TB-${s.slice(0, 4)}-${s.slice(4, 8)}-${s.slice(8, 12)}`;
}
const normKey = (k: unknown) => String(k ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "").replace(/^TB/, "").replace(/^(.{4})(.{4})(.{4}).*$/, "TB-$1-$2-$3");
const audit = (actor: string, action: string, license_id: string | null, detail: unknown) =>
  db.from("audit_log").insert({ actor, action, license_id, detail });

// ---------------- công khai: kích hoạt / kiểm tra ----------------
async function activateOrCheck(b: Record<string, unknown>, isActivate: boolean) {
  const key = normKey(b.key);
  const mid = String(b.machine_id ?? "").slice(0, 128);
  if (!/^TB-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}$/.test(key) || mid.length < 8) {
    await sleep(500);
    return json({ ok: false, reason: "invalid", message: "Mã bản quyền không đúng định dạng." });
  }
  const { data: lic } = await db.from("licenses").select("*").eq("license_key", key).maybeSingle();
  if (!lic) {
    await sleep(800);
    return json({ ok: false, reason: "not_found", message: "Mã bản quyền không tồn tại." });
  }
  if (lic.status === "locked") return json({ ok: false, reason: "locked", message: "Mã bản quyền đã bị khóa. Liên hệ nhà cung cấp." });
  if (new Date(lic.expires_at).getTime() < Date.now())
    return json({ ok: false, reason: "expired", message: "Mã bản quyền đã hết hạn ngày " + new Date(lic.expires_at).toLocaleDateString("vi-VN") + "." });

  const { data: acts } = await db.from("activations").select("*").eq("license_id", lic.id);
  const mine = (acts ?? []).find((a) => a.machine_id === mid);
  const used = (acts ?? []).filter((a) => !a.removed && a.machine_id !== mid).length;
  const now = new Date().toISOString();
  if (mine && !mine.removed) {
    await db.from("activations").update({ last_seen: now, app_version: b.app_version ?? null, machine_name: b.machine_name ?? mine.machine_name }).eq("id", mine.id);
  } else {
    if (!isActivate && mine?.removed)
      return json({ ok: false, reason: "removed", message: "Máy này đã bị gỡ khỏi mã bản quyền. Nhập lại mã để kích hoạt." });
    if (used >= lic.max_machines)
      return json({ ok: false, reason: "full", message: `Mã đã dùng hết ${lic.max_machines} máy. Gỡ bớt máy cũ hoặc nâng gói.` });
    if (mine) await db.from("activations").update({ removed: false, last_seen: now, machine_name: b.machine_name ?? null, app_version: b.app_version ?? null }).eq("id", mine.id);
    else await db.from("activations").insert({ license_id: lic.id, machine_id: mid, machine_name: String(b.machine_name ?? "").slice(0, 80), app_version: b.app_version ?? null });
    await audit("app", "activate", lic.id, { machine_id: mid, machine_name: b.machine_name });
  }
  const iat = Date.now();
  const ek = (await config()).engine_key;   // khóa giải mã lõi engine, chỉ phát cho giấy phép hợp lệ
  const token = await sign({
    v: 1, key, customer: lic.customer, plan: lic.plan, plan_name: PLANS[lic.plan]?.name ?? lic.plan,
    max: lic.max_machines, exp: lic.expires_at, mid,
    iat: new Date(iat).toISOString(), chk: new Date(iat + OFFLINE_DAYS * 86400000).toISOString(),
    ...(ek ? { ek } : {}),
  });
  return json({ ok: true, token });
}

// ---------------- quản trị ----------------
async function admin(req: Request, b: Record<string, unknown>) {
  const c = await config();
  const pw = req.headers.get("x-admin-password") ?? "";
  if (!pw || (await sha256hex(c.admin_salt + pw)) !== c.admin_hash) {
    await sleep(1200);
    return json({ ok: false, message: "Sai mật khẩu quản trị." }, 401);
  }
  const a = String(b.action);
  if (a === "admin_login") return json({ ok: true, plans: PLANS });
  if (a === "admin_list") {
    const { data: lics } = await db.from("licenses").select("*").order("created_at", { ascending: false });
    const { data: acts } = await db.from("activations").select("*").order("last_seen", { ascending: false });
    return json({ ok: true, plans: PLANS, licenses: lics ?? [], activations: acts ?? [] });
  }
  if (a === "admin_create") {
    const plan = PLANS[String(b.plan)] ? String(b.plan) : "co_ban";
    const days = Number(b.days) > 0 ? Number(b.days) : PLANS[plan].days;
    const row = {
      license_key: newKey(), customer: String(b.customer ?? "").trim().slice(0, 200) || "(chưa đặt tên)",
      tax_code: String(b.tax_code ?? "").trim().slice(0, 30) || null, contact: String(b.contact ?? "").trim().slice(0, 200) || null,
      plan, max_machines: Math.min(100, Math.max(1, Number(b.max_machines) || PLANS[plan].max)),
      expires_at: new Date(Date.now() + days * 86400000).toISOString(), note: String(b.note ?? "").slice(0, 500) || null,
    };
    const { data, error } = await db.from("licenses").insert(row).select().single();
    if (error) return json({ ok: false, message: error.message }, 400);
    await audit("admin", "create", data.id, row);
    return json({ ok: true, license: data });
  }
  if (a === "admin_update") {
    const id = String(b.id);
    const f = (b.fields ?? {}) as Record<string, unknown>;
    const upd: Record<string, unknown> = { updated_at: new Date().toISOString() };
    for (const k of ["customer", "tax_code", "contact", "note"]) if (k in f) upd[k] = String(f[k] ?? "").slice(0, 500) || null;
    if ("plan" in f && PLANS[String(f.plan)]) upd.plan = f.plan;
    if ("max_machines" in f) upd.max_machines = Math.min(100, Math.max(1, Number(f.max_machines) || 1));
    if ("status" in f && ["active", "locked"].includes(String(f.status))) upd.status = f.status;
    if ("expires_at" in f && !isNaN(Date.parse(String(f.expires_at)))) upd.expires_at = new Date(String(f.expires_at)).toISOString();
    if ("extend_days" in f) {
      const { data: cur } = await db.from("licenses").select("expires_at").eq("id", id).single();
      const base = Math.max(Date.now(), new Date(cur!.expires_at).getTime());
      upd.expires_at = new Date(base + Number(f.extend_days) * 86400000).toISOString();
    }
    const { data, error } = await db.from("licenses").update(upd).eq("id", id).select().single();
    if (error) return json({ ok: false, message: error.message }, 400);
    await audit("admin", "update", id, upd);
    return json({ ok: true, license: data });
  }
  if (a === "admin_remove_machine") {
    const { data, error } = await db.from("activations").update({ removed: true }).eq("id", String(b.activation_id)).select().single();
    if (error) return json({ ok: false, message: error.message }, 400);
    await audit("admin", "remove_machine", data.license_id, { machine_id: data.machine_id });
    return json({ ok: true });
  }
  return json({ ok: false, message: "Lệnh không hợp lệ." }, 400);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ ok: false, message: "Chỉ nhận POST." }, 405);
  let b: Record<string, unknown> = {};
  try { b = await req.json(); } catch { return json({ ok: false, message: "Dữ liệu không hợp lệ." }, 400); }
  try {
    const a = String(b.action ?? "");
    if (a === "activate") return await activateOrCheck(b, true);
    if (a === "check") return await activateOrCheck(b, false);
    if (a === "ping") return json({ ok: true, time: new Date().toISOString() });
    if (a.startsWith("admin_")) return await admin(req, b);
    return json({ ok: false, message: "Lệnh không hợp lệ." }, 400);
  } catch (e) {
    console.error(e);
    return json({ ok: false, reason: "server", message: "Máy chủ bản quyền gặp lỗi, thử lại sau." }, 500);
  }
});
