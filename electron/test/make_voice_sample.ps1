param([Parameter(Mandatory = $true)][string]$OutputPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } |
        Where-Object { $_.Culture.Name -eq 'zh-TW' -and $_.Name -like '*Hanhan*' } |
        Select-Object -First 1
    if ($null -eq $voice) { throw '找不到 Hanhan' }
    $synth.SelectVoice($voice.Name)
    $synth.SetOutputToWaveFile($OutputPath)
    $synth.Speak('小星')
} finally {
    $synth.Dispose()
}
