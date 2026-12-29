# إظهار الـtriggers في OP4

الأمر `cl_show_triggers 1` للتفعيل و`cl_show_triggers 0` للإيقاف؛ لا يوجد خيار له في قائمة Advanced. الإعداد مغلق افتراضيًا ويعمل في اللعب الفردي فقط.

العميل الآن يقرأ model العالم والخريطة الحالية (`world->entities`) ويستخرج منها كيانات `trigger_*` و`func_ladder` التي لها model من نوع `*N`، ثم يرسم أسطح الـsubmodel الخاص بكل trigger مباشرة عبر `pTriAPI` في `HUD_DrawTransparentTriangles`. لا يحتاج الخادم إلى إرسال أي snapshot ولا يتغير أي شيء في التصادم أو اللعب.

جدول الألوان والشفافية (50 للإضافة/Additive) مطابق لقيم BXT المنشورة: `func_ladder` أزرق سماوي، `trigger_changelevel` أخضر، `trigger_hurt` أحمر، `trigger_multiple` أزرق، `trigger_once` سماوي، `trigger_push` أصفر، `trigger_teleport` أخضر داكن، `trigger_transition` أرجواني، والباقي أبيض. أسطح كل trigger تنبض بنفس سرعة BXT (`sin(8 * time) * 0.05 + 50/255`).

**لا يوجد كود من BXT في المشروع**؛ التطابق سلوكي فقط، ورخصة MIT الخاصة به موثّقة في `LICENSES.md` ومرفقة نصها في `docs/licenses/BXT-MIT.txt`.

الطريقة تعتمد على قراءة الخريطة من جهة العميل، لذلك تعرض كل الـtriggers الموجودة في الخريطة منذ البداية؛ لا تعرف إن كان trigger معين قد عُطّل أثناء اللعب (مثل `trigger_hurt` أو `trigger_push` الذي يبدأ غير نشط) ولا تعكس تفعيله أو انتهاءه. التشغيل والإيقاف والألوان والأداء لم تُختبر داخل GoldSrc أو خرائط OP4؛ لا تُعتبر فحوص المصدر والبناء اختبارًا في اللعبة.
