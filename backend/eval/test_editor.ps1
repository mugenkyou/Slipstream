# A throwaway Windows app for eval/pc_live.py: a text box and a Save button that opens a real Save dialog.
param([string]$Folder)
Add-Type -AssemblyName System.Windows.Forms
$form = New-Object Windows.Forms.Form -Property @{ Text = "slipstream test editor"; Width = 520; Height = 300; StartPosition = "CenterScreen" }
$box = New-Object Windows.Forms.TextBox -Property @{ Multiline = $true; Left = 12; Top = 12; Width = 480; Height = 180; AccessibleName = "Body" }
$save = New-Object Windows.Forms.Button -Property @{ Text = "Save as"; Left = 12; Top = 210; Width = 120 }
$save.add_Click({
    $d = New-Object Windows.Forms.SaveFileDialog -Property @{ InitialDirectory = $Folder; FileName = "from-dialog.txt" }
    if ($d.ShowDialog($form) -eq "OK") { [IO.File]::WriteAllText($d.FileName, $box.Text) }
})
$form.Controls.AddRange(@($box, $save))
[void]$form.ShowDialog()
