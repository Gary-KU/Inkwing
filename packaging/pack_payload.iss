{ Only the published EN-ZH 1.3.0 file list can authorize a local restore.
  Never stage the original uninstall log, user files or arbitrary directories. }
const
  PackManifest = 'notices\SHA256SUMS.txt';
  PackDigest = '3994066a46a70e227811e729b08ac4eb771c8eeb9837e2c92c0bd8fb1793b286';
  PackFiles = 141;

function PackFile(Source, Target, Relative, Digest: String): Boolean;
var
  Path: String;
begin
  Result := False;
  Path := AddBackslash(Target) + Relative;
  if CompareText(Source, Target) <> 0 then
  begin
    if not ForceDirectories(ExtractFileDir(Path)) then Exit;
    if not CopyFile(AddBackslash(Source) + Relative, Path, False) then Exit;
  end;
  Result := CompareText(GetSHA256OfFile(Path), Digest) = 0;
end;

function CheckedPayload(Source, Target: String): Boolean;
var
  Lines: TArrayOfString;
  I: Integer;
  Relative: String;
begin
  Result := False;
  try
    if not PackFile(Source, Target, PackManifest, PackDigest) then Exit;
    if not LoadStringsFromFile(AddBackslash(Target) + PackManifest, Lines) then Exit;
    if GetArrayLength(Lines) <> PackFiles then Exit;
    for I := 0 to PackFiles - 1 do
    begin
      Relative := Copy(Lines[I], 67, Length(Lines[I]));
      StringChangeEx(Relative, '/', '\', True);
      if not PackFile(Source, Target, Relative, Copy(Lines[I], 1, 64)) then Exit;
    end;
    Result := True;
  except
    Log(GetExceptionMessage);
  end;
end;
