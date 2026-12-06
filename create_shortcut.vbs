' Cria o atalho "Redragon Magnetic" na Area de Trabalho (abre igual ao run.bat), com o icone original do driver.
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set lnk = sh.CreateShortcut(sh.SpecialFolders("Desktop") & "\Redragon Magnetic.lnk")
lnk.TargetPath = dir & "\run.bat"
lnk.WorkingDirectory = dir
lnk.IconLocation = dir & "\redragon.ico,0"
lnk.WindowStyle = 7
lnk.Description = "Redragon Magnetic - controle do teclado"
lnk.Save
MsgBox "Atalho criado na Area de Trabalho: Redragon Magnetic", 64, "Redragon Magnetic"
