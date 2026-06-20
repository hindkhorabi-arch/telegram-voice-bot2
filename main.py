import { Redis } from '@upstash/redis'

// ─── CONFIG ──────────────────────────────────────────────────────────────────
const BOT_TOKEN = "8298382805:AAGY8VntToRFLjigbmIJyVdBQL153VM79qk";
const TELEGRAM_API = `https://api.telegram.org/bot${BOT_TOKEN}`;

// تهيئة قاعدة البيانات لحفظ حالة التجميع مؤقتاً بين الطلبات السريعة
const redis = new Redis({
  url: process.env.KV_REST_API_URL || '',
  token: process.env.KV_REST_API_TOKEN || '',
})

// ─── HELPERS ─────────────────────────────────────────────────────────────────
function formatDuration(seconds: number): string {
  const s = Math.floor(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  if (h > 0) {
    return `${h}:${m.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  }
  return `${m}:${secs.toString().padStart(2, '0')}`;
}

function generateSpeedsTable(totalSeconds: number): string {
  let lines = ["⏱ *Duration at different speeds:*\n"];
  lines.push(`🔹 1.0x  (original) ─ \`${formatDuration(totalSeconds)}\``);
  const speeds = [1.25, 1.5, 1.75, 2.0];
  for (const sp of speeds) {
    lines.push(`🔸 ${sp}x  ──────── \`${formatDuration(totalSeconds / sp)}\``);
  }
  return lines.join('\n');
}

async function sendMessage(chatId: number, text: string) {
  await fetch(`${TELEGRAM_API}/sendMessage`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: chatId,
      text: text,
      parse_mode: 'Markdown'
    })
  });
}

// ─── MAIN WEBHOOK HANDLER ────────────────────────────────────────────────────
export async function POST(request: Request) {
  try {
    const payload = await request.json();
    if (!payload.message) return new Response('OK', { status: 200 });

    const message = payload.message;
    const chatId = message.chat.id;
    const userId = message.from.id;

    // التحقق من وجود ملف صوتي أو فويس أو فيديو نوت
    const audio = message.voice || message.audio || message.video_note;

    if (audio) {
      const duration = audio.duration;
      const redisKey = `batch:${userId}:${chatId}`;

      // جلب قائمة الأودوهات المرسلة في الثواني الأخيرة إن وجدت
      const existingData = await redis.get<string>(redisKey);
      let audioList: number[] = existingData ? JSON.parse(existingData) : [];
      
      // إضافة الأوديو الحالي للقائمة السحابية
      audioList.push(duration);
      await redis.set(redisKey, JSON.stringify(audioList), { ex: 5 }); // تنتهي صلاحية التخزين بعد 5 ثوانٍ تلقائياً

      // الانتظار الفوري لمدة 1.5 ثانية لمعاينة هل هناك فويس آخر قادم في الطريق أم لا
      await new Promise((resolve) => setTimeout(resolve, 1500));

      // جلب القائمة مجدداً بعد الانتظار لمعرفة العدد النهائي المحدث
      const finalData = await redis.get<string>(redisKey);
      if (!finalData) return new Response('OK', { status: 200 });

      const finalAudioList: number[] = JSON.parse(finalData);

      // إذا كان حجم القائمة الحالية يطابق الطول المحدث، يعني ذلك أن المستخدم توقف عن الإرسال ونقوم بالحساب فوراً
      if (finalAudioList.length === audioList.length) {
        // مسح المخزن المؤقت لمنع التكرار
        await redis.del(redisKey);

        if (finalAudioList.length === 1) {
          // فويس واحد فقط -> رد طبيعي فردي
          await sendMessage(chatId, generateSpeedsTable(finalAudioList[0]));
        } else {
          // عدة فويسات ورا بعض -> طباعة كل فويس لوحده أولاً ثم رسالة تجميعية شاملة في النهاية!
          for (let i = 0; i < finalAudioList.length; i++) {
