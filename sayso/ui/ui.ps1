param([string]$Folder)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $Folder 'ui.cs') -ReferencedAssemblies PresentationCore, PresentationFramework, WindowsBase, System.Xaml, System.Web.Extensions
[Ui]::Run($Folder)
