# هوية اللعبة في قائمة السيرفر (Opposing Force)

## المشكلة

كان المود يظهر في قائمة السيرفر باسم **"BugfixedHL + Opposing Force"**، فيبدو لأصحاب
Opposing Force أنه مود مختلف تمامًا، ولا يظهر الخادم给他们 إلا داخل «مود» مخصص.
السبب أن المود كان يستخدم **مجلد لعبة مستقلًا** (`gearbox_addon`) مع `liblist.gam` خاص به،
فكان المحرك يبلّغ عن مجلد مختلف واسم مختلف.

## ما الذي يحدّد ما يراه اللاعبون؟

ثلاثة أشياء منفصلة، وقد أخطأ المود في الثاني والثالث:

1. **مجلد اللعبة (`gamedir`)** — المحرك يضعه في ردّ `A2S_INFO` بالحقل `gamedir`، وهو
   ما تستخدمه واجهة قائمة السيرفر للتجميع والتصفية. المصدر في كود المحرك:
   `COM_FileBase(com_gamedir, gd)` ثم `Info_SetValueForKey(info, "gamedir", gd, ...)`.
   والخادم كان يُبلّغ `gearbox_addon` بدل `gearbox`.
2. **اسم اللعبة (`game`)** — يقرأه العميل من `liblist.gam` داخل مجلد اللعبة
   (`game "BugfixedHL + Opposing Force"` كان اسمًا مخصصًا).
3. **وصف الخادم (`description`)** — يمرّر المحرك نتيجة `GetGameDescription()` من DLL
   الخادم إلى نفس الردّ، وإلى تسجيله في خادم Steam Master عبر
   `SetGameDescription(pfnGetGameDescription())`. ومكتبتنا المدمجة كانت تُرجع
   `"Half-Life"` من قاعدة BHL.

إضافة إلى ذلك، مجلد اللعبة يحدّد **معرّف Steam**: `GetGameAppID()` في المحرك يحوّل
`gearbox` إلى `0x32` (تطبيق Opposing Force رقم 50) و`valve` إلى `70`، وأي مجلد آخر
يعود إلى 70. أي أن المود كان يعمل تحت هوية Half-Life من ناحية Steam.

## الحل: نفس نموذج BugfixedHL — بدون `liblist.gam`

BugfixedHL لا يوزّع `liblist.gam` إطلاقًا. يوزّع مجلد `valve_addon` بجانب `valve`،
ويطلب من اللاعب تفعيل **"Allow custom addon content"** من قائمة خيارات الفيديو.
عندها يضيف المحرك `valve_addon` كـ *مجلد محتوى إضافي* ضمن مسار البحث، فيُحمَّل
`valve_addon/dlls/hl.dll` و`valve_addon/cl_dlls/client.dll` بدل ملفات `valve`،
بينما تبقى هوية اللعبة هي هوية Half-Life الأصلية.

طبّقنا نفس النموذج على Opposing Force:

| | قبل | بعد |
|---|---|---|
| المجلد | `gearbox_addon` (مجلد لعبة) | `gearbox_addon` (مجلد محتوى بجانب `gearbox`) |
| `liblist.gam` | موجود باسم مخصص | **محذوف تمامًا** |
| أمر التشغيل | `hl.exe -game gearbox_addon -console` | `hl.exe -game gearbox -console` |
| `gamedir` المُبلَّغ | `gearbox_addon` | `gearbox` |
| معرّف Steam | 70 (Half-Life) | 50 (Opposing Force) |
| `description` | `Half-Life` | `Opposing Force` |

التغيير البرمجي في الوصف موثّق في `merge/patches/op4-game-description.patch` ومربوط في
`merge/bhl_base.py`، والتغيير في التغليف في `tools/package_op4_current_windows.py`
و`tools/package_release.py`. الاختبار: `tests/test_op4_game_identity.py`.

### لماذا لا يكفي حذف `liblist.gam` مع إبقاء `-game gearbox_addon`

لأن المحرك يقرأ `fallback_dir` **من `liblist.gam` الخاص بمجلد اللعبة**
(`CheckLiblistForFallbackDir`). بدونه:

- لا تُضاف خرائط Opposing Force ونماذجها إلى مسار البحث، فلا تُحمَّل الحملة.
- لا يُحدَّد `gamedll`، فيلجأ المحرك إلى تحميل DLL من `valve/dlls` (Half-Life retail)
  بدل DLL الخاص بنا.

لذلك لا بد من نقل التثبيت إلى `gearbox_addon` كمجلد محتوى، مع جعل `gearbox` مجلد اللعبة.

## خطوات التثبيت (Windows)

1. احذف مجلد `gearbox_addon` القديم (فيه `liblist.gam` القديم والاسم القديم).
2. فكّ الضغط في مجلد Half-Life بحيث يكون `gearbox_addon` أخًا لـ `gearbox` و`valve`.
   لا يُستبدل أي ملف من `gearbox` ولا `valve`.
3. شغّل اللعبة مرة وفعّل **"Allow custom addon content"** من خيارات الفيديو، ثم اخرج.
4. شغّل `hl.exe -game gearbox -console`.

بدون الخطوة 3 تعمل اللعبة، لكن用的是 ملفات Opposing Force الأصلية لا بنائنا.

## حدود ما تم التحقق منه

- **لم يُختبر داخل اللعبة.** لا يوجد في هذه البيئة تشغيل فعلي للعبة أو خادم.
- **توافق البروتوكول مع عميل Opposing Force أصلي غير مثبت.** الهوية الآن مطابقة
  للتجزئة، لكن عميل BHL/OP4 لدينا يرسل ويقبل رسائل إضافية وتوقّعات سلاح بزاوية
  64 خانة؛ فحتى لو ظهر الخادم لأصحاب اللعبة الأصلية، لا يثبت هذا أنهم يستطيعون
  لعبوا عليه. هذا يحتاج اختبارًا حقيقيًا من طرف ثالث.
- **الخيار مطلوب.** بدون "Allow custom addon content" لا يُحمَّل بناءنا إطلاقًا.
- **لم نكتب داخل `gearbox` ولا `valve`**: لا نلمس ملفات اللعبة الأصلية، ولا حاجة
  لنسخ أو تعديل أي ملف تجاري.
- **بنية `gearbox_addon` التي كانت في الحزمة السابقة** (بما فيها `liblist.gam`)
  أصبحت غير صالحة؛ يجب حذفها كما في الخطوة 1.

## مصادر التحقق

- صفحة تثبيت BugfixedHL الرسمية: التثبيت على Steam = استخراج `valve_addon` بجانب
  `valve` ثم تفعيل "Allow custom addon content" من خيارات الفيديو، **بدون** أي
  `liblist.gam`.
- كود المحرك (ReHLDS، مطابق لبنية محرك GoldSrc):
  - `CheckLiblistForFallbackDir()`: يقرأ `fallback_dir` من `liblist.gam` الخاص
    بمجلد اللعبة، ويضيف `<gamedir>_addon` إلى مسار البحث «GAME» **قبل** مجلد
    اللعبة نفسه عندما يكون الخيار مفعّلًا (`BEnableAddonsFolder()` / `addons_folder`).
  - `GetGameAppID()`: `gearbox` → 50.
  - `SVC_Info` / `SV_Connection`: `gamedir` من `COM_FileBase(com_gamedir)` و
    `description` من `pfnGetGameDescription()`.
- `gearbox/liblist.gam` من نسخة علنية متداولة لملفات Opposing Force الأصلية:
  `game "Opposing Force"` و`gamedll "dlls\opfor.dll"`.
- النسخة المرجعية لقواعد OP4 في `src/game/server/op4/reference/dlls/gamerules.h`
  تُرجع `"Opposing Force"` من `GetGameDescription()`.
