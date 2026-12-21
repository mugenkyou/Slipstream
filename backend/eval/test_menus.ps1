# Fixture for pc_menus.py: a native menu, a context menu, a double-click list and a text box. Writes what happened to menu.log.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$f = New-Object Windows.Forms.Form; $f.Text = "slipstream live check"; $f.Width = 700; $f.Height = 420; $f.StartPosition = "CenterScreen"
$log = Join-Path $args[0] "menu.log"
function Note($t) { Add-Content -Path $log -Value $t }
# classic Win32 menu (class #32768)
$main = New-Object Windows.Forms.MainMenu
$file = New-Object Windows.Forms.MenuItem "File"
$exp = New-Object Windows.Forms.MenuItem "Export report"; $exp.add_Click({ Note "export" })
$null = $file.MenuItems.Add($exp); $null = $main.MenuItems.Add($file); $f.Menu = $main
# context menu on a button
$b = New-Object Windows.Forms.Button; $b.Text = "Budget row"; $b.Left = 40; $b.Top = 60; $b.Width = 200; $b.add_Click({ Note "row-click" })
$cm = New-Object Windows.Forms.ContextMenuStrip
$i = $cm.Items.Add("Rename row"); $i.add_Click({ Note "rename" })
$j = $cm.Items.Add("Copy row"); $j.add_Click({ Note "copy" })
$b.ContextMenuStrip = $cm; $f.Controls.Add($b)
$l = New-Object Windows.Forms.ListBox; $l.Left = 40; $l.Top = 120; $l.Width = 300; $null = $l.Items.Add("notes.txt"); $null = $l.Items.Add("plan.txt")
$l.add_DoubleClick({ Note ("open " + $l.SelectedItem) }); $f.Controls.Add($l)
$t = New-Object Windows.Forms.TextBox; $t.Left = 40; $t.Top = 240; $t.Width = 500; $t.AccessibleName = "Long note"; $t.MaxLength = 100000; $f.Controls.Add($t)
$typed = Join-Path $args[0] "typed.txt"
$t.add_TextChanged({ Set-Content -Path $typed -Value $t.Text -NoNewline })
$f.TopMost = $true; $f.add_Shown({ $f.Activate() })
[void]$f.ShowDialog()
