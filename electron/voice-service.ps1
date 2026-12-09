$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech

function Send-Message([hashtable]$Message) {
    [Console]::Out.WriteLine(($Message | ConvertTo-Json -Compress -Depth 5))
    [Console]::Out.Flush()
}

$engine = $null
try {
    $info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
        Where-Object { $_.Culture.Name -eq 'zh-TW' } | Select-Object -First 1
    if ($null -eq $info) { throw '這台電腦沒有繁體中文辨識引擎' }
    $engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
    $engine.SetInputToDefaultAudioDevice()
    $grammar = New-Object System.Speech.Recognition.DictationGrammar
    $engine.LoadGrammar($grammar)
    Send-Message @{
        type = 'ready'
        engine = $info.Description
        culture = $info.Culture.Name
        input = 'default-audio-device'
        local = $true
    }

    while (($line = [Console]::In.ReadLine()) -ne $null) {
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        $request = $null
        $id = $null
        try {
            $request = $line | ConvertFrom-Json
            $id = $request.id
            $action = [string]$request.action
            if ($action -eq 'stop') {
                Send-Message @{ type = 'stopped'; id = $id }
                break
            }
            if ($action -eq 'configure') {
                if ($null -ne $wakeGrammar) {
                    $engine.UnloadGrammar($wakeGrammar)
                    $wakeGrammar = $null
                }
                $assistantName = [string]$request.assistantName
                if (-not [string]::IsNullOrWhiteSpace($assistantName)) {
                    # 將動態名字加入本機語法，降低同音字造成的喚醒失敗。
                    $builder = New-Object System.Speech.Recognition.GrammarBuilder($assistantName)
                    $builder.Culture = $info.Culture
                    $wakeGrammar = New-Object System.Speech.Recognition.Grammar($builder)
                    $wakeGrammar.Priority = 10
                    $wakeGrammar.Weight = 1.0
                    $engine.LoadGrammar($wakeGrammar)
                }
                Send-Message @{
                    type = 'configured'
                    id = $id
                    assistant_name = $assistantName
                }
                continue
            }
            if ($action -eq 'wake' -or $action -eq 'listen') {
                $seconds = if ($action -eq 'wake') { 1 } else { 12 }
                $result = $engine.Recognize([TimeSpan]::FromSeconds($seconds))
                Send-Message @{
                    type = 'recognition'
                    id = $id
                    action = $action
                    text = if ($null -eq $result) { '' } else { [string]$result.Text }
                    confidence = if ($null -eq $result) { 0.0 } else { [double]$result.Confidence }
                    no_speech = ($null -eq $result)
                }
                continue
            }
            if ($action -eq 'recognize_file') {
                # 僅供隔離驗證使用：真實辨識引擎讀取測試 WAV，不保存麥克風音訊。
                $path = [System.IO.Path]::GetFullPath([string]$request.filePath)
                try {
                    $engine.SetInputToWaveFile($path)
                    $result = $engine.Recognize([TimeSpan]::FromSeconds(20))
                    Send-Message @{
                        type = 'recognition'
                        id = $id
                        action = $action
                        text = if ($null -eq $result) { '' } else { [string]$result.Text }
                        confidence = if ($null -eq $result) { 0.0 } else { [double]$result.Confidence }
                        no_speech = ($null -eq $result)
                    }
                } finally {
                    $engine.SetInputToDefaultAudioDevice()
                }
                continue
            }
            throw "未知語音操作：$action"
        } catch {
            Send-Message @{ type = 'error'; id = $id; message = $_.Exception.Message; fatal = $false }
        }
    }
} catch {
    Send-Message @{ type = 'error'; id = $null; message = $_.Exception.Message; fatal = $true }
    exit 1
} finally {
    if ($null -ne $engine) { $engine.Dispose() }
}
