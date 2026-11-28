# المرجع الهندسي: Lambda-fix / BHL × Opposing Force

> **الغرض:** سجل هندسي قابل للتدقيق لما هو موجود، وما تم ربطه وبناؤه، وما لم يُنفّذ أو لم يُختبر. لا تعتبر وجود ملف أو نجاح فحص ترجمة دليلاً على عمله داخل اللعبة.
>
> **حالة اللقطة (2026-11-24):** الفرع `arena/4b36a45d-lambda-fix`. أُضيفت إصلاحات مصدرية للنواقص المذكورة أدناه، وأصبحت محفوظة في `merge/bhl_base.py` عبر `merge/patches/bhl-op4-map-entities.patch` كي تبقى عند إعادة التوليد. لم يُنتج DLL/حزمة جديدة ولم يُختبر داخل اللعبة؛ الحزمة `0.1.8-beta` لا تحتوي هذه التعديلات.

## 1. ملخص تنفيذي

المشروع يجمع عميل **BugfixedHL (BHL)** مع أنظمة/كيانات/أسلحة **Opposing Force (OP4)**. بناء Windows الحالي يضم عميل BHL وDLL خادم OP4 المعدّل. المحتوى الأصلي للعبة — الخرائط والنماذج والأصوات وملفات الوسائط — لا يُعاد توزيعه؛ يُتوقع وجود تثبيت OP4 للمستخدم.

**الحالة الدقيقة الآن:**

- مصدر BHL وOP4 موجود في `bhl-op4/`، مع سجلات منشأ في `bhl-op4/PROVENANCE.json` ومخرجات تحقق ترجمة في `bhl-op4/PORT_STATUS.json`.
- 10 أسلحة OP4 مميزة لها تسجيل خادم وربط عميل/تنبؤ وأحداث وفق الفحوص الساكنة؛ 9 منها ضمن سلوك `impulse 101` المطابق لمرجع OP4، والـPenguin ليس ضمن ذلك الأمر.
- إصلاح الوحوش/كيانات خريطة `of4a2` موجود في حزمة Windows `0.1.8-beta`: `monster_pitdrone` و`trigger_xen_return` وكيانا هدف Displacer. المستخدم أفاد بأنه أصبح يرى الوحوش؛ هذا تأكيد استخدام من المستخدم، وليس اختباراً مستقلاً لكل وحش أو خريطة.
- نُقل `env_spritetrain` مع تسجيل `trigger_geneworm_hit` و`trigger_playerfreeze` و`trigger_ctfgeneric`، وسُجل `info_player_coop` وalias `item_vest`؛ كما أُصلح `trigger_kill_nogib` كي يبقى touch trigger فعلياً. هذه حالات مصدر/تسجيل، لا قبول لعب.
- إصلاح اختيار السلاح والتغييرات أعلاه موجودة في المصدر وقواعد التوليد، لكنها **غير مبنية** بعد. لم يتوفر مترجم 32-bit أو HL1 Source SDK في هذه البيئة.
- فحوص المصدر الحالية (`merge --check`, hygiene, audit, واختبارات وحدات المصدر) ناجحة. هذا لا يثبت إمكان إعادة بناء Windows/Linux أو صحة التشغيل.
- لا يوجد اختبار GoldSrc آلي في هذه البيئة؛ لم يُشغّل Half-Life، ولا توجد خريطة BSP محلية للتحقق. تقارير سابقة تتضمن عبارات «يعمل» لكنها ليست سجلاً تفصيلياً لكل سلاح أو كيان؛ تُعامل كبلاغات تاريخية لا كقبول اختبار.

### تحديث إصلاح النواقص (2026-11-24)

- **موجود ومربوط في المصدر:** تنفيذ OP4 لـ`trigger_geneworm_hit`, `trigger_playerfreeze`, `trigger_ctfgeneric` و`env_spritetrain`؛ تسجيل `info_player_coop` ليتطابق مع بحث spawn؛ وتسجيل `item_vest` كـalias لـ`CItemSuit`.
- **دعم CTF المحلي:** `trigger_ctfgeneric` يتعامل مع حالات الفريقين، ويتجنب فهرسة `teamscores` عند `team_no == CTFTeam::None`.
- **إصلاح إضافي:** `trigger_kill_nogib` يحتفظ بـ`SOLID_TRIGGER` حتى يصل callback اللمس. هذه وحدها مراجعة مصدرية، لا اختبار collision داخل GoldSrc.
- هذه التغييرات مدمجة في مسار التوليد (`merge/bhl_base.py` + patch مسمى)، ومحمية باختبارات المصدر في `tests/test_op4_map_entities.py` (5 source/generator regression tests).
- التحقق الذي أُنجز: 4 اختبارات للكيانات و8 اختبارات أسلحة ناجحة؛ `merge.bhl_base --check`, `tools/audit_op4_sources.py --check`, `check_hygiene.py`, `check_about_version.py`, و`git diff --check` ناجحة.
- **غير منجز:** compile/link حديث. `tools/verify_bhl_base.py --compile --no-fetch-sdk` لم يجد compiler 32-bit/HL1 SDK، فلا يوجد build قابل للتسليم. لم يُشغل Half-Life ولم يُختبر أي كيان داخل اللعبة.

## 2. مصادر المشروع وحدود كل طبقة

| الطبقة | المصدر المثبت | الدور |
|---|---|---|
| BHL base | `tmp64/BugfixedHL-Rebased` عند `4d32095e3c33d5ca60809d9c51f8aafe51c0a521` | عميل VGUI2 وواجهة HL، أنظمة الحركة/اللعب الأساسية، أسلحة HL، وكود الخادم الأساسي. |
| OP4 | `twhl-community/halflife-op4-updated` عند `5368be7f8eba14b05236c7c52ad5f6b11fd95e55` | أسلحة وكيانات OP4، أنظمة الخادم، co-op/CTF، الحبال، وتعريفات/سلوكيات اللعبة. |
| HLSDK | `ValveSoftware/halflife` عند `b1b5cf5892918535619b2937bb927e46cb097ba1` | أصل SDK/API المستخدم للمقارنة والتوافق. |
| طبقة هذا المشروع | 11 ملف glue مسجل في `PROVENANCE.json` | توافق أنواع/واجهات، ربط تنبؤ وأحداث أسلحة العميل، وبعض glue للكيانات والـCTF. ليست بديلاً عن أنظمة BHL أو محرك GoldSrc. |

الـ`bhl-op4/PROVENANCE.json` يسجل 694 ملفاً منسوباً إلى BHL، و154 ملفاً منسوباً إلى OP4، و11 ملف glue للمشروع. ويسجل 14 ملفاً في CMake العميل و66 في CMake الخادم (80 مدخلاً إجمالاً). هذه أعداد ملفات/مصادر، وليست عدداً للميزات المثبتة وقت التشغيل.

### مسارا البناء ليسا دليلاً واحداً

- `build-evidence/bhl-windows/`: Windows PE32، MSVC/Win32. سجل البناء يذكر 462 وحدة ترجمة ونجاح الربط. ملفا DLL المسجلان يعودان إلى CI `46135770326`، قبل تعديل التبديل التلقائي الحالي.
- `build-evidence/bhl-base/`: مخرجات Linux ELF32/GLIBC 2.17 لبناء BHL تاريخي. هذه ليست مطابقة تلقائياً لحزمة Windows.
- بيان الحزمة التاريخية يسجل أن عميل Linux يستخدم BHL، بينما يستخدم الخادم OP4 المثبت لدى المستخدم. هذا ليس إثبات تكافؤ Linux/Windows.
- حزمة Windows `build-evidence/bhl-windows-mod/v0.1.8-beta/` هي حزمة المستخدم الحالية للإصلاحات السابقة؛ بصمتها المسجلة `d6d4b62755c4f74f0978ed5f51e93777b5371463af8c2032a4cbcd633da52786`. لا تحتوي تعديل تبديل السلاح الحالي.

## 3. مصفوفة الأنظمة

| النظام | حالة المصدر/الربط | دليل البناء المتاح | حالة وقت التشغيل / النقص |
|---|---|---|---|
| BHL client وVGUI2 | مدمج في شجرة BHL؛ مع تغييرات واجهة/تنبؤ OP4 مسجلة بقواعد merge | عميل Windows وLinux تاريخيان موجودان | لا يوجد اختبار واجهة آلي داخل GoldSrc بهذه البيئة. |
| أسلحة HL الأساسية | مصدر BHL، وتظهر في مخزون السلاح الأساسي | ضمن بناء BHL | تفاصيل إطلاق/إعادة تلقيم/حركة كل سلاح غير موثقة كاختبار مستقل. |
| أسلحة OP4 العشرة | ملفات المصدر موجودة؛ 10 أصناف OP4 فريدة مربوطة بتنبؤ العميل وأحداثها وفق `audit_op4_sources.py` و`weapon_inventory.py` | فحوص ساكنة؛ سجل `PORT_STATUS` السابق يذكر 68/71 ملف OP4 قابلاً للترجمة كـELF32 و14/14 من ملفات client glue | لا يثبت ذلك إطلاق/أنيميشن/صوت/ذخيرة داخل اللعبة. 9 أسلحة تدخل في `impulse 101` المرجعي؛ Penguin لا يدخل فيه. |
| اختيار السلاح عند نفاد الذخيرة | المصدر الحالي يفوّض `CHalfLifeRules::GetNextBestWeapon()` إلى `HLGetNextBestWeapon()`؛ التغيير المحلي غير مبني بعد | لا يوجد DLL حديث لهذا التغيير | يحتاج اختباراً داخل اللعبة: إطلاق آخر طلقة، إبقاء/إفلات زر الإطلاق، وجود سلاح بديل، الذخيرة الاحتياطية، والأسلحة ذات أعلام المنع. |
| وحوش/كيانات OP4 | مصادر OP4 كثيرة مسجلة ضمن الشجرة | حزمة Windows السابقة احتوت إضافات `of4a2` | المستخدم أبلغ عن ظهور الوحوش. لا توجد مصفوفة اختبار لكل وحش/حركة/ضرر/حفظ. |
| `of4a2` / Displacer | `monster_pitdrone`، `pitdronespike`، `trigger_xen_return`، `info_displacer_earth_target`، `info_displacer_xen_target` مذكورة في ملاحظات بناء `0.1.8-beta` | جرى فحص وجود أسماء/رموز في DLL وقت البناء السابق | ظهور الوحوش أبلغ عنه المستخدم؛ لم يوثّق بعد اختبار رحلة Displacer إلى Xen والعودة بعد save/load. |
| `env_spritetrain` | نُقل تنفيذ `CSpriteTrain` من OP4 وسُجل `env_spritetrain` في مصدر الشجرة | لا يوجد build حديث | موجود على مستوى المصدر فقط؛ يلزم compile/link واختبار map فعلي. |
| الكيانات `*_dead` | مستثناة من النطاق الحالي حسب قرار المستخدم | — | لا تدّعِ أن جميع أسماء classnames في جميع خرائط OP4 مغطاة. |
| الحبال / electrified wire | مصادر OP4 موجودة ومرتبطة ضمن أنظمة الخادم/الحركة | بعض وحدات المصدر ضمن فحص الترجمة | يلزم اختبار grapple والحبل والأسلاك فعلياً؛ لا يكفي وجود الملفات. |
| OP4 co-op وCTF | `info_player_coop` و`trigger_ctfgeneric` مسجلان في المصدر؛ trigger CTF يدعم الفريقين ويحمي فهرسة team score | لا يوجد build/قبول runtime حديث | الإصلاح مصدرّي فقط؛ يلزم اختبار spawn/score/HUD في خرائط co-op وCTF. |
| Gene Worm | `trigger_geneworm_hit` مسجل وموجود مصدره في شجرة BHL+OP4 | لا يوجد build/اختبار خريطة حديث | يلزم التحقق من خرائط الحملة وسلوك الضرر/targets داخل اللعبة. |
| صوت/موسيقى OP4 | إعداد ينسخ الوسائط من تثبيت المستخدم عبر helper | الحزمة لا تحوي MP3 أصلياً | تقرير سابق يقول إن موسيقى OP4 ظهرت، لكن لا يوجد تسجيل اختبار لكل `trigger_cdaudio` أو startup. |
| خرائط/نماذج/أصوات/وسائط | لا تُضمّن في الحزمة | يعتمد التشغيل على تثبيت `gearbox` الخاص بالمستخدم | أي تثبيت ناقص للأصول قد يبدو كخلل في الكود؛ يجب التحقق من مصدر الأصل ومسار `fallback_dir`. |
| حفظ/استعادة الحالة | إصلاح حقلي Displacer مسجل في ملاحظات `0.1.8-beta` | لا يوجد اختبار save/load مرفق | يلزم اختبار حفظ/تحميل لكل نظام ذي state غير عادي (Displacer، Grapple، Penguin، CTF، الوحوش). |

## 4. النواقص المعروفة بدقة

### 4.1 نتيجة مقارنة تسجيل الكيانات مع OP4 وFGD

في اللقطة السابقة، أظهر فحص ساكن يقارن `LINK_ENTITY_TO_CLASS` وFGD وجود 9 أسماء غير مسجلة. إصلاحات هذه الجولة عالجت النواقص الأربعة المحددة (`trigger_geneworm_hit`, `trigger_playerfreeze`, `trigger_ctfgeneric`, `info_player_coop`) وأضيفت `env_spritetrain` و`item_vest`. الجدول التالي يحتفظ بنتيجة census التاريخية، مع تحديث حالة هذه العناصر إلى «موجود في المصدر»؛ لا يثبت الفحص النصي أن أي classname مستخدم في BSP غير موجود هنا.

| classname | الدليل/وظيفته | التقدير |
|---|---|---|
| `trigger_geneworm_hit` | `dlls/triggers.cpp:2632` وFGD `halflife-op4.fgd:3357`؛ نُقل تنفيذ OP4 وسُجل في الشجرة. | **موجود في المصدر فقط**؛ يلزم فحص BSP واختبار الضرر/targets. |
| `trigger_playerfreeze` | `dlls/triggers.cpp:2468` وFGD `halflife-op4.fgd:3371`؛ نُقل التنفيذ الذي يغيّر تحكم اللاعب عبر `EnableControl()` وسُجل. | **موجود في المصدر فقط**؛ يلزم فحص BSP واختبار المشاهد. |
| `trigger_ctfgeneric` | `dlls/triggers.cpp:2741` وFGD `halflife-op4.fgd:3486`؛ نُقل وسُجل مع دعم قواعد CTF المحلية وحماية فهرسة الفريق. | **موجود في المصدر فقط**؛ لا يثبت اكتمال HUD/العميل أو سلوك CTF داخل اللعبة. |
| `info_player_coop` | FGD `halflife-op4.fgd:1880` وكود الاختيار يبحثان عن classname؛ أُضيف تسجيل `LINK_ENTITY_TO_CLASS(info_player_coop, CPointEntity)`. | **التعارض مسوّى في المصدر**؛ يلزم اختبار spawn تعاوني على خريطة فعلية. |
| `env_spritetrain` | `dlls/plats.cpp:979` وFGD؛ كيان sprite على مسار، غائب محلياً ومذكور في ملاحظات `0.1.8-beta` كعنصر ديكوري في `of4a2`. | **مؤجل/منخفض الأولوية** ما لم يظهر مستخدماً في خرائط أخرى أو يؤثر على اللعب. |
| `item_vest` | `dlls/items.cpp:201` alias لـ`item_suit` مع تعليق upstream بأنه غير مستخدم؛ ليس classname معلناً في FGD. | **لا يُعامل كنقص وظيفي حالياً**؛ افحص الخرائط فقط إن ظهر الاسم في BSP. |
| `monster_alien_slave_dead`, `monster_houndeye_dead`, `monster_skeleton_dead` | أسماء جثث فقط، مستثناة صراحة من النطاق الحالي حسب قرار المستخدم. | **مستثناة عمداً**، لا تدخل قائمة الإصلاح الحالية. |
| `monster_handgrenade` | FGD `halflife-op4.fgd:2082`، لكن لم يُعثر على تسجيل/تنفيذ له في مصدر OP4 المثبت أو الشجرة. | **غالباً تعريف FGD قديم/غير مدعوم**؛ لا تصنفه كميزة مطلوبة دون دليل BSP. |
| `trigger_kill_nogib` | أضيف تنفيذ trigger محلي مع `InitTrigger()` وإبقاء `SOLID_TRIGGER` كي يعمل touch callback. | **موجود في المصدر فقط**؛ لا يوجد اختبار تصادم/runtime. |

كذلك أظهر الفحص أن 99 ملف `.cpp` من OP4 لا يوجد لها مسار مطابق في مجلد `op4/dlls` المحلي. هذا فرق أسماء ومسارات فقط، وليس عدّاً للميزات: مشروعنا يستخدم BHL كقاعدة وقد يدمج النظير الوظيفي في ملف آخر. يلزم مقارنة سلوك/وظيفة لكل ملف ذي صلة؛ لا يصح عدّها 99 ميزة مفقودة. المقارنة أعلاه تخص تسجيلات classnames، ويبقى فحص BSP هو الحاسم.

- **`*_dead`:** أصناف جثث مستثناة صراحة من نطاق الوحوش وفق قرار المستخدم؛ لا تصنفها كـ«مفقودة» ما لم يطلب المستخدم تضمينها.
- **تغطية الخرائط:** المقارنة التاريخية كانت لخرائط `of2a1` و`of2a1b` و`of4a2` فقط. ملفات BSP غير موجودة في هذا المستودع، فلا أستطيع تأكيد ما إذا كانت triggers أعلاه موجودة في بقية الحملة. لا يوجد ادعاء أن كل classnames في كل الخرائط مغطاة.

### 4.2 أجزاء عميل OP4 غير مربوطة كملفات مستقلة

`PROVENANCE.json` يسجل 26 ملفاً تحت `port_pending` (غير موصولين إلى CMake بهذه الشجرة)، منها:

- ملفات عميل OP4: `com_weapons.cpp`, `death.cpp`, `ev_common.cpp`, `ev_hldm.cpp`, `events.cpp`, `hl_baseentity.cpp`, `hl_events.cpp`, `hl_objects.cpp`, `hl_weapons.cpp`, `hud_flagicons.cpp`, `hud_playerbrowse.cpp`, `hud_spectator.cpp`, `overview.cpp`, `saytext.cpp`, `scoreboard.cpp`, `tri.cpp`, `util.cpp`.
- Particle manager: `particleman/CBaseParticle.cpp`, `CFrustum.cpp`, `CMiniMem.cpp`, `IParticleMan_Active.cpp`.
- ملفات خادم مرجعية/غير مربوطة: `UserMessages.cpp`, `Wxdebug.cpp`, `pitdrone.cpp`, `squeakgrenade.cpp`, `world.cpp`.

وجودها في `port_pending` يعني أنها ليست ضمن قائمة CMake الموثقة لهذا الدمج، ولا يثبت وحده أن ميزة مستخدمة في هدف BHL الحالي مفقودة؛ بعض وظائفها لها نظير BHL أو تُستخدم فقط مع عميل OP4 كامل. لكن ميزات OP4 متعددة اللاعبين/المشاهدة/مؤشرات CTF التي تعتمد على تلك الطبقة **غير مثبتة التكافؤ** ويجب تحديدها بحسب الخرائط/نمط اللعب المطلوب.

### 4.3 نتائج فحص الترجمة السابقة

`bhl-op4/PORT_STATUS.json` لقطة سابقة، لا تشمل تعديل تبديل السلاح الحالي:

- OP4: `68/71` ملفاً اجتازوا فحص ترجمة منفرد إلى ELF32؛ الثلاثة غير الناجحة: `Wxdebug.cpp` بسبب `tchar.h`، و`squeakgrenade.cpp` بسبب ثوابت SQUEAK غير معرّفة في سياق الفحص، و`world.cpp` بسبب اختلاف واجهات/رموز عالم BHL وOP4.
- BHL server: `101/106`؛ خمس ملفات غير ناجحة في فحص المصدر المعزول: `AI_BaseNPC_Schedule.cpp`, `CBugfixedServer.cpp`, `glock.cpp`, `mpstubb.cpp`, `stats.cpp`، مع أخطاء تشمل واجهات `Vector`، و`appversion.h`، وتعريف `CGlock`، وتواقيع member pointer، ومسار `shake.h`.
- Client glue: `14/14` في الفحص السابق.

هذه **فحوص ترجمة لوحدات منفردة** وليست اختبارات DLL/لعبة. أما مخرجات Windows الموثقة فنجحت في بناء/ربط PE32 في CI سابق، لكنها لا تتضمن التعديل الحالي.

### 4.4 بوابات/آثار بناء غير متسقة الآن

نتائج تشغيل هذه الجولة على المصدر الحالي:

- `python3 tools/check_hygiene.py`: ناجح (291 ملفاً نصياً).
- `python3 -m unittest tests.test_op4_map_entities -v`: 5 اختبارات مصدرية ناجحة.
- `python3 -m unittest tests.test_op4_weapons -v`: 8 اختبارات ناجحة؛ هذه اختبارات ربط/مصدر وليست تشغيل GoldSrc.
- `python3 tools/audit_op4_sources.py --check`: ناجح، ويؤكد تسجيلات الكيانات السبعة ساكناً.
- `python3 -m merge.bhl_base --check --out bhl-op4`: ناجح بعد تحديث provenance للمصدر المحلي.
- `python3 tools/check_about_version.py`: ناجح؛ About يطابق الحزمة الحالية `0.1.8-beta`. لم تُرفع النسخة إلى 0.1.9 لأن لا توجد حزمة جديدة مُبنية.
- `python3 tools/verify_bhl_base.py --compile --no-fetch-sdk`: لم يجد compiler 32-bit أو HL1 Source SDK؛ **لم يحدث compile/link**.

هذه النجاحات تخص سلامة المصدر والبيانات الوصفية فقط. لا يصح اعتبار الحزمة `0.1.8-beta` حاوية لهذه الإصلاحات، ولا وصفها بأنها جاهزة للتسليم الثنائي أو مختبرة داخل اللعبة.

## 5. ما لا يزال يحتاج مراجعة/اختباراً

### أولوية 1 — التبديل التلقائي

1. الحصول على HL1 Source SDK ومترجم 32-bit ثم بناء DLL/حزمة تجريبية من الشجرة الحالية؛ لا تُستبدل حزمة `0.1.8-beta` التاريخية ولا يُرفع رقم About قبل إنتاج حزمة جديدة مطابقة.
2. اختبار داخل اللعبة: آخر طلقة بمخزن مع احتياطي، آخر ذخيرة بلا احتياطي، زر إطلاق مضغوط ثم إفلاته، سلاح بديل من الوزن نفسه وبديل من وزن مختلف، ولا يوجد بديل.
3. اختبار flags: السلاح ذو `ITEM_FLAG_NOAUTOSWITCHEMPTY` يجب ألا يبدّل تلقائياً؛ والمرشح ذو `ITEM_FLAG_NOAUTOSWITCHTO` يجب ألا يُختار.
4. اختبار single-player أولاً؛ ثم co-op/CTF إن كانا ضمن هدف الإصدار.

### أولوية 2 — إصلاح سلامة سجلات المصدر والبناء

1. تحليل فروق الـ13 ملفاً بين `bhl-op4/` و`PROVENANCE.json`؛ تحديد أيها merge مقصود وأيها drift.
2. تجديد `SOURCES.sha256` والـmanifests بعد البناء الفعلي، ثم ضمان تطابق `mod/dlls/opfor.dll` مع الـDLL المبني.
3. تشغيل بوابات hygiene/source-audit/weapon-inventory وCMake/CI بعد أن تكون provenance قابلة للتحقق؛ لا تعتمد على تعديل hashes وحدها قبل توثيق سبب التغيير.

### أولوية 3 — قبول اللعب

- تغطية خريطة-بخريطة لكل BSP متاح للمستخدم بمقارنة `classname` مع التسجيل الحقيقي (لا مجرد وجود النص في DLL).
- بروتوكول لكل سلاح: select/HUD/ammo/fire/reload/empty/switch/animation/sound/effects/model/alternate fire.
- بروتوكول لكل عائلة وحوش: spawn/AI/pathfinding/attack/death/save-load؛ وتوثيق classname واسم الخريطة.
- اختبار Displacer داخل Xen والعودة بعد save/load؛ Rope/Grapple، CTF/co-op، الموسيقى والـHUD متعدد اللاعبين حسب النطاق.
- اختبار Linux مستقلاً؛ لا تفترض أن خادم Linux المرفق هو نفس خادم Windows المعدّل.

## 6. تعريف «النظام مفقود» المستخدم هنا

يُسجل كل عنصر بإحدى الحالات التالية كي لا تختلط الأدلة:

1. **مصدر موجود:** تعريف/تنفيذ في الشجرة.
2. **مربوط:** مدرج في CMake أو مسار التسجيل الفعلي.
3. **مترجم:** وحدة أو DLL بُنيت بنجاح من نفس النسخة المصدرية.
4. **معبأ:** الملف موجود داخل ZIP ويطابق manifest/hash.
5. **مختبر وقت التشغيل:** تجربة موثقة في اللعبة مع نتيجة قابلة للتكرار.

إذا توقفت الأدلة عند (1) أو (2)، فهذا لا يثبت أن الميزة تعمل. وإذا لم تُفحص خريطة أو نمط لعب، تُكتب **«غير معلوم/غير مغطى»** لا «مكتمل» ولا «مكسور».

## 7. ملفات المصدر المرجعية

- منشأ وتوصيلات CMake: `bhl-op4/PROVENANCE.json`.
- حالة فحوص ترجمة الوحدات: `bhl-op4/PORT_STATUS.json` (لقطة سابقة للتعديل المحلي الحالي).
- تدقيق الأسلحة والربط: `build-evidence/source-audit/OP4_SOURCE_AUDIT.json` و`build/docs/OP4_SOURCE_AUDIT.md`.
- أسئلة/بروتوكول الاختبار التاريخي: `build/docs/OP4_RUNTIME_TESTS.md`؛ يجب قراءة خلايا «works» كتقارير سابقة، لا كاختبار مستقل موثق.
- بصمات/بيانات DLL Windows: `build-evidence/bhl-windows/MANIFEST.json` و`SOURCES.sha256`.
- حزمة الوحوش الحالية: `build-evidence/bhl-windows-mod/v0.1.8-beta/BUILD_NOTES.txt`.
