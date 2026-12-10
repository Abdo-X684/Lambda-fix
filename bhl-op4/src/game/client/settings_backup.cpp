#include "settings_backup.h"
#include "hud.h"
#include "cl_util.h"
#include <cstdio>
#include <cstring>
#include <vector>
#include <string>

// قائمة الإعدادات التي يجب حفظها
static const char* g_szSettingsToSave[] = {
    // HUD Colors
    "hud_color",
    "hud_armor_color",
    "hud_color1",
    "hud_color2",
    "hud_color3",
    "hud_color4",
    "hud_color_override",
    
    // Crosshair
    "cl_crosshair_color",
    "cl_cross_alpha",
    "cl_cross_gap",
    "cl_cross_size",
    "cl_cross_thickness",
    "cl_cross_outline",
    "cl_cross_dot",
    
    // General
    "cl_killsound",
    "cl_showplayerids",
    "cl_spectator_autocamera",
    "default_fov",
    "cl_op4_nightvision_overlay",
    "cl_run_start_campaign",
    "cl_run_start_of1a1",
    
    // Chat
    "cl_chat_log",
    "cl_chat_log_other",
    "cl_chat_demo_record",
    
    // More Options
    "cl_enable_html_motd",
    
    nullptr
};

// اسم ملف الإعدادات
static const char* g_szSettingsFile = "lambda_fix_settings.cfg";

// حفظ جميع الإعدادات في الملف
void SaveAdvancedSettings()
{
    // المسار الكامل للملف في gearbox/
    char szFilePath[512];
    snprintf(szFilePath, sizeof(szFilePath), "%s/%s", "gearbox", g_szSettingsFile);
    
    FILE* pFile = fopen(szFilePath, "w");
    if (!pFile)
    {
        gEngfuncs.Con_Printf("Failed to save settings to %s\n", szFilePath);
        return;
    }
    
    gEngfuncs.Con_Printf("Saving Lambda Fix settings to %s\n", szFilePath);
    
    // كتابة رأس الملف
    fprintf(pFile, "// Lambda Fix Advanced Settings Backup\n");
    fprintf(pFile, "// هذا الملف يتم إنشاؤه تلقائياً لحفظ إعداداتك\n");
    fprintf(pFile, "// لا تقم بتعديل هذا الملف يدوياً\n\n");
    
    // حفظ كل إعداد
    for (int i = 0; g_szSettingsToSave[i] != nullptr; i++)
    {
        const char* szCvarName = g_szSettingsToSave[i];
        cvar_t* pCvar = gEngfuncs.pfnGetCvarPointer(szCvarName);
        
        if (pCvar)
        {
            fprintf(pFile, "%s \"%s\"\n", szCvarName, pCvar->string);
        }
    }
    
    fclose(pFile);
    gEngfuncs.Con_Printf("Settings saved successfully\n");
}

// تحميل الإعدادات من الملف
void LoadAdvancedSettings()
{
    char szFilePath[512];
    snprintf(szFilePath, sizeof(szFilePath), "%s/%s", "gearbox", g_szSettingsFile);
    
    FILE* pFile = fopen(szFilePath, "r");
    if (!pFile)
    {
        // الملف غير موجود، هذا طبيعي في أول مرة
        return;
    }
    
    gEngfuncs.Con_Printf("Loading Lambda Fix settings from %s\n", szFilePath);
    
    char szLine[1024];
    int nSettingsLoaded = 0;
    
    while (fgets(szLine, sizeof(szLine), pFile))
    {
        // تخطي التعليقات والسطور الفارغة
        if (szLine[0] == '/' || szLine[0] == '\n' || szLine[0] == '\r')
            continue;
        
        // إزالة newline
        szLine[strcspn(szLine, "\n\r")] = 0;
        
        // تحليل السطر: cvar_name "value"
        char szCvarName[256];
        char szValue[512];
        
        if (sscanf(szLine, "%255s \"%511[^\"]\"", szCvarName, szValue) == 2)
        {
            // التحقق من أن هذا cvar موجود في قائمتنا
            bool bValid = false;
            for (int i = 0; g_szSettingsToSave[i] != nullptr; i++)
            {
                if (strcmp(g_szSettingsToSave[i], szCvarName) == 0)
                {
                    bValid = true;
                    break;
                }
            }
            
            if (bValid)
            {
                gEngfuncs.Cvar_Set(szCvarName, szValue);
                nSettingsLoaded++;
            }
        }
    }
    
    fclose(pFile);
    gEngfuncs.Con_Printf("Loaded %d settings\n", nSettingsLoaded);
}

// أمر console لحفظ الإعدادات
void Cmd_SaveSettings()
{
    SaveAdvancedSettings();
}

// أمر console لتحميل الإعدادات
void Cmd_LoadSettings()
{
    LoadAdvancedSettings();
}

// تهيئة نظام حفظ الإعدادات
void InitSettingsBackup()
{
    // تسجيل أوامر console
    gEngfuncs.pfnAddCommand("save_lambda_settings", Cmd_SaveSettings);
    gEngfuncs.pfnAddCommand("load_lambda_settings", Cmd_LoadSettings);
    
    // تحميل الإعدادات عند بدء التشغيل
    LoadAdvancedSettings();
}
