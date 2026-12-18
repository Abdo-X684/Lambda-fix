add_sources(
	CMakeLists.txt
	bitvec.h
	CGameVersion.cpp

	# OP4-MERGE: server timing helper plus OP4's stateless client prediction stub
	op4_weapon_timing.cpp
	op4_weapon_timing.h

	CGameVersion.h
	ClientSupportsFlags.h
	enum_utils.h
	IBugfixedServer.h
	IGameVersion.h
	mathlib.cpp
	voice_common.h
)

get_sources( GAME_SHARED_SRCS )
clear_sources()

set( GAME_SHARED_SRCS "${GAME_SHARED_SRCS}" PARENT_SCOPE )
