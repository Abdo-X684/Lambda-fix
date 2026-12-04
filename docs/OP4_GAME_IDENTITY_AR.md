# هوية اللعبة في قائمة السيرفر (Opposing Force)

## المشكلة

كان المود يعلن عن نفسه في قائمة السيرفر باسم **"BugfixedHL + Opposing Force"**، فلا يظهر
لأصحاب اللعبة الأصلية إلا ضمن مود مختلف، ولا يطابق اسم اللعبة الذي تتوقعه نسخة
Opposing Force الأصلية.

## لماذا كان الاسم هو المشكلة

هناك سلسلتان مستقلتان، وكلتاهما كانتا خاطئتين:

1. **اسم اللعبة على جانب العميل** — يقرأ المحرك هذا الاسم من المفتاح `game` داخل
   `liblist.gam` في مجلد المود، ويستخدمه في عنوان النافذة وفي تصفية قائمة السيرفر.
   كان الاسم `"BugfixedHL + Opposing Force"` أي اسمًا مخصصًا للمود.
2. **وصف الخادم** — يمرّر المحرك نتيجة `GetGameDescription()` من مكتبة الخادم إلى
   ردّ `A2S_INFO` (الحقل `description`) وإلى تسجيله في خادم Steam Master
   (`SetGameDescription`). كانت مكتبتنا المدمجة تُرجع `"Half-Life"` من قاعدة BHL.

في النسخة الأصلية من Gearbox: `gearbox/liblist.gam` يحتوي `game "Opposing Force"`،
وقواعد اللعبة الأصلية (نسخة مرجعية محفوظة في `src/game/server/op4/reference/dlls/gamerules.h`)
تُرجع `"Opposing Force"` من `GetGameDescription()`. لذلك كان الحل هو مطابقة الأصل.

## ما تم تغييره

| المكان | قبل | بعد |
|---|---|---|
| `gearbox_addon/liblist.gam` → `game` | `BugfixedHL + Opposing Force` | `Opposing Force` |
| `src/game/server/gamerules.h` → `CGameRules::GetGameDescription()` | `Half-Life` | `Opposing Force` |
| `src/game/server/client.cpp` → fallback قبل إنشاء قواعد اللعبة | `Half-Life` | `Opposing Force` |

التغيير البرمجي موثّق في `merge/patches/op4-game-description.patch` ومربوط في
`merge/bhl_base.py`، وأُضيف اختبار `tests/test_op4_game_identity.py`.

## حلّ فوري لتثبيتك الحالي (بلا انتظار بناء جديد)

افتح `<Half-Life>/gearbox_addon/liblist.gam` وعدّل السطر الأول إلى:

```
game "Opposing Force"
```

هذا وحده يغيّر اسم اللعبة كما يظهر في نافذة عميلك وفي تصفية قائمة السيرفر.
أما وصف الخادم (`description`) فيتغير فقط عند استبدال `hl.dll` بالبناء الجديد.

## حدود ما تم التحقق منه

- **لم يُختبر داخل اللعبة.** لا يوجد تشغيل فعلي للعبة أو خادم في هذه البيئة.
- **التوافق مع عميل Opposing Force الأصلي غير مثبت.** تطابق الاسم يجعل الخادم
  يظهر ويعود كأنه من نفس اللعبة، لكنه لا يثبت أن عميل اللعبة الأصلية يستطيع
  الاتصال بخادم مبني على BHL (بروتوكول، `delta.lst`، محتوى، ورسائل BHL الخاصة).
- **اسم المجلد ما زال `gearbox_addon`**، فقد تظهر بعض القوائم اسم المجلد بدل اسم اللعبة.
- **`type "singleplayer_only"` لم يتغير**؛ إن كان العميل يخفي قوائم اللعب الجماعي
  جزئيًا فهذا موضوع منفصل عن التسمية.
- تسمية ملفات `liblist.gam` في أدوات التغليف (`tools/package_release.py`،
  `tools/create_playable_mod.py`، `tools/package_op4_current_windows.py`) حُدِّثت لتنتج
  الاسم الجديد.

## مصادر التحقق

- `gearbox/liblist.gam` من نسخة متداولة علنية لملفات Opposing Force الأصلية:
  `game "Opposing Force"`.
- كود خادم HL1 (ReHLDS، مطابق لبنية المحرك الأصلي) يبيّن أن حقل `description` في
  `A2S_INFO` يأتي من `pfnGetGameDescription()` وأن تسجيل Steam Master يستخدم
  `SetGameDescription(pfnGetGameDescription())`.
