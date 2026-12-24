# Used only when Sayso runs from source; the installed Sayso.exe has these parts compiled in.
param([string]$Role, [string]$Folder)
$ErrorActionPreference = 'Stop'
if ($Role -eq 'read') {
  Add-Type -Path (Join-Path $Folder 'reader.cs') -ReferencedAssemblies UIAutomationClient, UIAutomationTypes, WindowsBase, System.Core, Microsoft.CSharp, System.Web.Extensions
  [Reader]::Run()
} else {
  Add-Type -Path (Get-ChildItem $Folder -Filter *.cs | Where-Object Name -ne 'reader.cs').FullName -ReferencedAssemblies PresentationCore, PresentationFramework, WindowsBase, System.Xaml, System.Web.Extensions, System.Core, Microsoft.CSharp, System.Windows.Forms, System.Drawing, System.Speech
  [Ui]::Run($Folder)
}
