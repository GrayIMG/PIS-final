$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech

function Send-Message([hashtable]$Message) {
    [Console]::Out.WriteLine(($Message | ConvertTo-Json -Compress -Depth 4))
    [Console]::Out.Flush()
}

$synth = $null
try {
    $request = [Console]::In.ReadLine() | ConvertFrom-Json
    $text = [string]$request.text
    if ([string]::IsNullOrWhiteSpace($text)) { throw '沒有可播放的文字' }
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $voice = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } |
        Where-Object { $_.Culture.Name -eq 'zh-TW' -and $_.Name -like '*Hanhan*' } |
        Select-Object -First 1
    if ($null -eq $voice) {
        $voice = $synth.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo } |
            Where-Object { $_.Culture.Name -eq 'zh-TW' } | Select-Object -First 1
    }
    if ($null -eq $voice) { throw '這台電腦沒有繁體中文發聲引擎' }
    $synth.SelectVoice($voice.Name)
    $synth.Rate = 0
    $synth.Volume = 100
    Send-Message @{ type = 'speech-started'; id = [string]$request.id; voice = $voice.Name; local = $true }
    $synth.Speak($text)
    Send-Message @{ type = 'speech-completed'; id = [string]$request.id; voice = $voice.Name }
} catch {
    Send-Message @{ type = 'error'; id = if ($null -ne $request) { [string]$request.id } else { $null }; message = $_.Exception.Message }
    exit 1
} finally {
    if ($null -ne $synth) { $synth.Dispose() }
}
