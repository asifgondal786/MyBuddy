# Local Windows speech only. No network calls.
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

function Emit([string]$Message) {
    [Console]::Out.WriteLine($Message)
    [Console]::Out.Flush()
}

try {
    Add-Type -AssemblyName System.Speech
    $info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
        Where-Object { $_.Culture.Name -eq "en-US" } |
        Select-Object -First 1
    if (-not $info) {
        $info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
            Select-Object -First 1
    }
    if (-not $info) { throw "Is PC pe koi local speech recognizer installed nahi." }
    $engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
    $engine.SetInputToDefaultAudioDevice()
    $engine.InitialSilenceTimeout = [TimeSpan]::FromSeconds(8)
    $engine.BabbleTimeout = [TimeSpan]::FromSeconds(6)
    $engine.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(700)
    $engine.EndSilenceTimeoutAmbiguous = [TimeSpan]::FromMilliseconds(1100)

    $choices = New-Object System.Speech.Recognition.Choices
    [void]$choices.Add("buddy")
    [void]$choices.Add("hey buddy")
    [void]$choices.Add("ok buddy")
    $wake = New-Object System.Speech.Recognition.Grammar(
        (New-Object System.Speech.Recognition.GrammarBuilder($choices)))
    $dict = New-Object System.Speech.Recognition.DictationGrammar
    $dict.Enabled = $false
    $engine.LoadGrammar($wake)
    $engine.LoadGrammar($dict)

    Emit "READY"
    while ($true) {
        $line = [Console]::In.ReadLine()
        if ($null -eq $line) { break }
        $line = $line.Trim()
        if ($line -eq "" ) { continue }
        if ($line -eq "QUIT") { break }
        if ($line -eq "WAKE") {
            $wake.Enabled = $true
            $dict.Enabled = $false
        } elseif ($line -eq "TASK") {
            $wake.Enabled = $false
            $dict.Enabled = $true
        } else {
            Emit "ERR unknown command"
            continue
        }
        $result = $engine.Recognize()
        if ($null -eq $result -or [string]::IsNullOrWhiteSpace($result.Text)) {
            Emit "TIMEOUT"
        } else {
            Emit ("HEARD " + $result.Text.Trim())
        }
    }
} catch {
    Emit ("ERR " + $_.Exception.Message)
} finally {
    if ($engine) { $engine.Dispose() }
}
