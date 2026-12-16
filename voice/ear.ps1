# Local Windows speech only. No network calls.
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

function Emit([string]$Message) {
    [Console]::Out.WriteLine($Message)
    [Console]::Out.Flush()
}

function New-WakeGrammar([string[]]$Names) {
    $choices = New-Object System.Speech.Recognition.Choices
    foreach ($n in $Names) {
        if ($n -and $n.Trim() -ne "") { [void]$choices.Add($n.Trim()) }
    }
    return New-Object System.Speech.Recognition.Grammar(
        (New-Object System.Speech.Recognition.GrammarBuilder($choices)))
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

    $wakeNames = @("buddy", "hey buddy", "ok buddy")
    $wake = New-WakeGrammar $wakeNames
    $dict = New-Object System.Speech.Recognition.DictationGrammar
    $dict.Enabled = $false
    $engine.LoadGrammar($wake)
    $engine.LoadGrammar($dict)

    Emit "READY"
    while ($true) {
        $line = [Console]::In.ReadLine()
        if ($null -eq $line) { break }
        $line = $line.Trim()
        if ($line -eq "") { continue }
        if ($line -eq "QUIT") { break }
        if ($line -eq "INFO") {
            Emit ("INFO " + $info.Culture.Name + "|" + $info.Name)
            continue
        }
        if ($line -like "SAY *") {
            $text = $line.Substring(4).Trim()
            try {
                $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
                $synth.Speak($text)
                $synth.Dispose()
                Emit "OK"
            } catch {
                Emit ("ERR " + $_.Exception.Message)
            }
            continue
        }
        if ($line -like "ALIASES *") {
            $parts = @()
            foreach ($p in $line.Substring(8).Split("|")) {
                $t = $p.Trim()
                if ($t -ne "") { $parts += $t }
            }
            if ($parts.Count -eq 0) { Emit "ERR aliases khali"; continue }
            try {
                $first = $parts[0]
                $names = @($first, ("hey " + $first), ("ok " + $first)) + $parts
                $names = @($names | Select-Object -Unique)
                $engine.UnloadAllGrammars()
                $wake = New-WakeGrammar ([string[]]$names)
                $dict = New-Object System.Speech.Recognition.DictationGrammar
                $dict.Enabled = $false
                $engine.LoadGrammar($wake)
                $engine.LoadGrammar($dict)
                Emit "OK"
            } catch {
                Emit ("ERR " + $_.Exception.Message)
            }
            continue
        }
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
            # confidence bhi bhejo: 0.9 = saaf awaaz, 0.2 = shor/shak
            $conf = [math]::Round($result.Confidence, 2)
            Emit ("HEARD " + $conf.ToString([System.Globalization.CultureInfo]::InvariantCulture) + "`t" + $result.Text.Trim())
        }
    }
} catch {
    Emit ("ERR " + $_.Exception.Message)
} finally {
    if ($engine) { $engine.Dispose() }
}
