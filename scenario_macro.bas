Attribute VB_Name = "ScenarioMacro"
Option Explicit

' Runs the Scenario sheet for every site and for cycles of concentration (COC) 2 to 10,
' and lists the withdrawal of each design on a "COC sweep" sheet.
' Install: Tools > Macro > Visual Basic Editor, File > Import File, then save the workbook as .xlsm.
Public Sub BuildCocSweep()
    Dim wsIn As Worksheet, wsList As Worksheet, wsOut As Worksheet
    Dim oldSite As Variant, oldSupply As Variant, oldCoc As Variant
    Dim r As Long, outRow As Long, coc As Long, errNum As Long, errText As String

    Set wsIn = ThisWorkbook.Worksheets("Scenario")
    Set wsList = ThisWorkbook.Worksheets("Lists")
    oldSite = wsIn.Range("in_site").Value
    oldSupply = wsIn.Range("in_supply").Value
    oldCoc = wsIn.Range("in_coc").Value

    On Error GoTo CleanUp
    Application.ScreenUpdating = False
    Set wsOut = GetOrAddSheet("COC sweep")
    wsOut.Cells.Clear
    wsOut.Range("A1:F1").Value = Array("Site", "COC", "IT load (MW)", "A withdrawal (m3/yr)", _
                                       "B withdrawal (m3/yr)", "C withdrawal (m3/yr)")
    wsIn.Range("in_supply").Value = "potable"
    outRow = 2
    For r = 2 To wsList.Cells(wsList.Rows.Count, "A").End(xlUp).Row
        wsIn.Range("in_site").Value = wsList.Cells(r, "A").Value
        For coc = 2 To 10
            wsIn.Range("in_coc").Value = coc
            Application.Calculate
            wsOut.Cells(outRow, 1).Value = wsIn.Range("in_site").Value
            wsOut.Cells(outRow, 2).Value = coc
            wsOut.Cells(outRow, 3).Value = wsIn.Range("in_load_mw").Value
            wsOut.Range(wsOut.Cells(outRow, 4), wsOut.Cells(outRow, 6)).Value = wsIn.Range("B16:D16").Value
            outRow = outRow + 1
        Next coc
    Next r
    wsOut.Rows(1).Font.Bold = True
    wsOut.Range("D:F").NumberFormat = "#,##0"
    wsOut.Columns("A:F").AutoFit

CleanUp:
    errNum = Err.Number
    errText = Err.Description
    ' Put the user's inputs back even if the loop failed
    wsIn.Range("in_site").Value = oldSite
    wsIn.Range("in_supply").Value = oldSupply
    wsIn.Range("in_coc").Value = oldCoc
    Application.ScreenUpdating = True
    If errNum <> 0 Then MsgBox "COC sweep stopped: " & errText, vbExclamation
End Sub

Private Function GetOrAddSheet(ByVal sheetName As String) As Worksheet
    Dim ws As Worksheet
    For Each ws In ThisWorkbook.Worksheets
        If ws.Name = sheetName Then
            Set GetOrAddSheet = ws
            Exit Function
        End If
    Next ws
    Set GetOrAddSheet = ThisWorkbook.Worksheets.Add(After:=ThisWorkbook.Worksheets(ThisWorkbook.Worksheets.Count))
    GetOrAddSheet.Name = sheetName
End Function
