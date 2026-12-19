///////////////////////////////////////////////////////////
// Client scheme resource file
//
// The contents of this file will be merged with ClientSchemeBase.res.
// This file won't be automatically changed on update.
//
// See ClientSchemeBase.res for what can be changed.
//
///////////////////////////////////////////////////////////
#base "ClientSchemeBase.res"

Scheme
{
	Colors
	{
		// Example: no deathnotice background
		// "KF_Background"			"0 0 0 0"
	}
	
	Fonts
	{
		// The Gearbox viewport used a chunky orange title face for its CTF menus.
		// Hemi Head 426 is already bundled and registered by ClientSchemeBase.res.
		"CTFMenuTitle"
		{
			"1" { "name" "Hemi Head 426" "tall" "20" "weight" "400" "antialias" "0" "yres" "0 599" }
			"2" { "name" "Hemi Head 426" "tall" "26" "weight" "400" "antialias" "0" "yres" "600 1199" }
			"3" { "name" "Hemi Head 426" "tall" "30" "weight" "400" "antialias" "0" "yres" "1200 6000" }
		}
		"CTFMenuButton"
		{
			"1" { "name" "Hemi Head 426" "tall" "16" "weight" "400" "antialias" "0" "yres" "0 599" }
			"2" { "name" "Hemi Head 426" "tall" "21" "weight" "400" "antialias" "0" "yres" "600 1199" }
			"3" { "name" "Hemi Head 426" "tall" "24" "weight" "400" "antialias" "0" "yres" "1200 6000" }
		}
		"CTFMenuDetail"
		{
			"1" { "name" "Hemi Head 426" "tall" "19" "weight" "400" "antialias" "0" "yres" "0 599" }
			"2" { "name" "Hemi Head 426" "tall" "24" "weight" "400" "antialias" "0" "yres" "600 1199" }
			"3" { "name" "Hemi Head 426" "tall" "28" "weight" "400" "antialias" "0" "yres" "1200 6000" }
		}
		"CTFMenuBriefing"
		{
			"1" { "name" "Hemi Head 426" "tall" "13" "weight" "400" "antialias" "0" "yres" "0 599" }
			"2" { "name" "Hemi Head 426" "tall" "17" "weight" "400" "antialias" "0" "yres" "600 1199" }
			"3" { "name" "Hemi Head 426" "tall" "19" "weight" "400" "antialias" "0" "yres" "1200 6000" }
		}
		// Example: If uncommented, most text will have a shadow for better readability
		// Notice: "dropshadow" is not compatible with "antialias" (engine bug)
		// "Default"
		// {
		// 	"1"
		// 	{
		// 		"antialias"		"0"
		// 		"dropshadow"	"1"
		// 	}
		// 	"2"
		// 	{
		// 		"antialias"		"0"
		// 		"dropshadow"	"1"
		// 	}
		// 	"3"
		// 	{
		// 		"antialias"		"0"
		// 		"dropshadow"	"1"
		// 	}
		// 	"4"
		// 	{
		// 		"antialias"		"0"
		// 		"dropshadow"	"1"
		// 	}
		// 	"5"
		// 	{
		// 		"antialias"		"0"
		// 		"dropshadow"	"1"
		// 	}
		// }
	}
}
