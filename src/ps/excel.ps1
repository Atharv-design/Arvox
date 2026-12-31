# Arvox: Excel skills (0.42.0). Works on the workbook already open in Excel. The arguments come in a JSON file (-In), the answer
# goes to a JSON file (-Out). Nothing from the arguments is ever run as code: they are only column names, values and choices.
# Every action reads its own result back (fields, order, filter, chart count) so Arvox can check that it really happened.
param([string]$In, [string]$Out)
$ErrorActionPreference = "Stop"

function Answer($obj) { $obj | ConvertTo-Json -Depth 5 -Compress | Out-File -FilePath $Out -Encoding utf8 }

try {
    $a = Get-Content -Raw -Encoding UTF8 -Path $In | ConvertFrom-Json
    try { $xl = [Runtime.InteropServices.Marshal]::GetActiveObject("Excel.Application") }
    catch { Answer @{ ok = $false; error = "Excel is not open" }; exit }
    $wb = $null
    if ($a.hwnd) {                                     # the workbook whose own window is the one in front, never another
        foreach ($b in $xl.Workbooks) { foreach ($w in $b.Windows) { try { if ([int64]$w.Hwnd -eq [int64]$a.hwnd) { $wb = $b } } catch {} } }
        if ($null -eq $wb) { Answer @{ ok = $false; error = "The Excel window in front belongs to another Excel. Close the other Excel windows and say it again" }; exit }
    } else { $wb = $xl.ActiveWorkbook }
    if ($null -eq $wb) { Answer @{ ok = $false; error = "No workbook is open in Excel" }; exit }
    $shown = [IO.Path]::GetFileNameWithoutExtension([string]$wb.Name)
    if ($a.window -and -not ([string]$a.window).ToLower().Contains($shown.ToLower())) { Answer @{ ok = $false; error = "The workbook in front is not the one Excel has active. Click into it and say it again" }; exit }
    if ($a.sheet) {
        $ws = $null
        foreach ($s in $wb.Worksheets) { if ($s.Name -ieq $a.sheet) { $ws = $s } }
        if ($null -eq $ws) { Answer @{ ok = $false; error = "There is no sheet called $($a.sheet)" }; exit }
    } else { $ws = $wb.ActiveSheet }

    $used = $ws.UsedRange
    $top = $used.Row; $left = $used.Column
    $last = $top + $used.Rows.Count - 1; $right = $left + $used.Columns.Count - 1
    if ($used.Rows.Count -lt 2) { Answer @{ ok = $false; error = "The sheet has no table with a header row" }; exit }

    # a column by its header text: exact first, then a header that contains the words (only when exactly one does)
    function Col([string]$name) {
        $want = $name.Trim().ToLower(); $part = @()
        for ($c = $left; $c -le $right; $c++) {
            $h = ([string]$ws.Cells.Item($top, $c).Text).Trim().ToLower()
            if ($h -eq $want) { return $c }
            if ($h -and ($h.Contains($want) -or $want.Contains($h))) { $part += $c }
        }
        if ($part.Count -eq 1) { return $part[0] }
        throw "There is no column called $name"
    }
    function Head($c) { return [string]$ws.Cells.Item($top, $c).Text }

    switch ($a.action) {
        "pivot" {
            $rc = Col $a.rows; $vc = Col $a.values
            $agg = @{ sum = -4157; count = -4112; average = -4106; max = -4136; min = -4139 }[[string]$a.agg]
            if ($null -eq $agg) { $agg = -4157 }
            $src = $ws.Range($ws.Cells.Item($top, $left), $ws.Cells.Item($last, $right))
            $cache = $wb.PivotCaches().Create(1, $src)
            $new = $wb.Worksheets.Add()
            $n = 1; $base = "Pivot"
            while ($true) { $taken = $false; foreach ($s in $wb.Worksheets) { if ($s.Name -eq "$base $n") { $taken = $true } }; if (-not $taken) { break }; $n++ }
            $new.Name = "$base $n"
            $pt = $cache.CreatePivotTable($new.Range("A3"), "ArvoxPivot$n")
            $pt.PivotFields((Head $rc)).Orientation = 1
            if ($a.columns) { $cc = Col $a.columns; $pt.PivotFields((Head $cc)).Orientation = 2 }
            $null = $pt.AddDataField($pt.PivotFields((Head $vc)), "$($a.agg) of $(Head $vc)", $agg)
            $rows = @(); foreach ($f in $pt.RowFields) { $rows += [string]$f.Name }
            $data = @(); foreach ($f in $pt.DataFields) { $data += [string]$f.Name }
            Answer @{ ok = $true; sheet = $new.Name; row_fields = $rows; data_fields = $data }
        }
        "sort" {
            $c = Col $a.column
            $order = 1; if ($a.order -eq "descending") { $order = 2 }
            $ws.Sort.SortFields.Clear()
            $null = $ws.Sort.SortFields.Add($ws.Range($ws.Cells.Item($top + 1, $c), $ws.Cells.Item($last, $c)), 0, $order)
            $ws.Sort.SetRange($ws.Range($ws.Cells.Item($top, $left), $ws.Cells.Item($last, $right)))
            $ws.Sort.Header = 1
            $ws.Sort.Apply()
            $first = @(); $sorted = $true; $prev = $null
            for ($r = $top + 1; $r -le [Math]::Min($last, $top + 8); $r++) {
                $v = $ws.Cells.Item($r, $c).Value2; $first += [string]$v
                if ($null -ne $prev -and $null -ne $v) {
                    $cmp = 0
                    if (($prev -is [double]) -and ($v -is [double])) { $cmp = $prev.CompareTo($v) } else { $cmp = [string]::Compare([string]$prev, [string]$v, $true) }
                    if (($order -eq 1 -and $cmp -gt 0) -or ($order -eq 2 -and $cmp -lt 0)) { $sorted = $false }
                }
                $prev = $v
            }
            Answer @{ ok = $true; column = (Head $c); sorted = $sorted; first = $first }
        }
        "filter" {
            $c = Col $a.column; $field = $c - $left + 1
            $range = $ws.Range($ws.Cells.Item($top, $left), $ws.Cells.Item($last, $right))
            if ($a.value) { $null = $range.AutoFilter($field, [string]$a.value) } else { if ($ws.AutoFilterMode) { $null = $range.AutoFilter($field) } }
            $on = $false; $crit = ""
            if ($ws.AutoFilterMode) { $f = $ws.AutoFilter.Filters.Item($field); $on = [bool]$f.On; if ($on) { $crit = [string]$f.Criteria1 } }
            Answer @{ ok = $true; on = $on; criteria = $crit }
        }
        "chart" {
            $x = Col $a.x; $y = Col $a.y
            $types = @{ column = 51; bar = 57; line = 4; pie = 5 }
            $t = $types[[string]$a.type]; if ($null -eq $t) { $t = 51 }
            $before = $ws.ChartObjects().Count
            $src = $xl.Union($ws.Range($ws.Cells.Item($top, $x), $ws.Cells.Item($last, $x)), $ws.Range($ws.Cells.Item($top, $y), $ws.Cells.Item($last, $y)))
            $edge = $ws.Cells.Item($top, $right + 2)
            $shape = $ws.Shapes.AddChart2(-1, $t, $edge.Left, $edge.Top, 420, 260)
            $shape.Chart.SetSourceData($src)
            Answer @{ ok = $true; charts_before = $before; charts_after = $ws.ChartObjects().Count; chart_type = [int]$shape.Chart.ChartType; series = [int]$shape.Chart.SeriesCollection().Count }
        }
        default { Answer @{ ok = $false; error = "Unknown action" } }
    }
}
catch { Answer @{ ok = $false; error = $_.Exception.Message } }
