#include "EngineInterface.h"
#include "NewGameDialog.h"
#include "Taskbar.h"

void CTaskbar::OnOpenNewGameDialog()
{
	if( !m_hNewGameDialog )
	{
		m_hNewGameDialog = new CNewGameDialog( this );
		PositionDialog( m_hNewGameDialog );
	}

	m_hNewGameDialog->Activate();
}
