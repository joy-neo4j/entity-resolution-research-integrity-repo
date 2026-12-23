param(
    [string]$EnvFile = ".env"
)

$resolvedEnvFile = Resolve-Path -LiteralPath $EnvFile -ErrorAction Stop
$loadedCount = 0

foreach ($rawLine in Get-Content -LiteralPath $resolvedEnvFile -Encoding UTF8) {
    $line = $rawLine.Trim()
    if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
        continue
    }

    $separator = $line.IndexOf("=")
    $name = $line.Substring(0, $separator).Trim()
    $value = $line.Substring($separator + 1).Trim()
    if ($name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
        continue
    }

    if ($value.Length -ge 2) {
        $first = $value.Substring(0, 1)
        $last = $value.Substring($value.Length - 1, 1)
        if (($first -eq '"' -and $last -eq '"') -or ($first -eq "'" -and $last -eq "'")) {
            $value = $value.Substring(1, $value.Length - 2)
        }
    }

    $value = [regex]::Replace($value, '\$\{([A-Za-z_][A-Za-z0-9_]*)\}', {
        param($match)
        $referencedValue = [Environment]::GetEnvironmentVariable($match.Groups[1].Value, "Process")
        if ($null -eq $referencedValue) {
            return $match.Value
        }
        return $referencedValue
    })

    Set-Item -Path "Env:$name" -Value $value
    $loadedCount++
}

Write-Host "Loaded $loadedCount .env entries into this PowerShell process (values not displayed)."
