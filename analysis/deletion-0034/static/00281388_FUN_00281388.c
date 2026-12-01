// FUN_00281388
// Ghidra VMA: 00281388; ELF VMA = Ghidra - 0x100000

int FUN_00281388(uint param_1)

{
  int iVar1;
  undefined2 local_10;
  undefined2 local_e;
  undefined1 local_c;
  undefined1 local_b;
  undefined1 local_a;
  undefined1 local_9;
  uint local_8;
  int iStack_4;
  
  if (param_1 < 0x74) {
    iVar1 = (int)(char)(&DAT_003d7b30)[param_1];
  }
  else {
    iVar1 = 2;
  }
  local_b = 0;
  local_c = 2;
  local_a = 0;
  local_10 = 0x2300;
  local_9 = 0;
  local_e = 0xff00;
  local_8 = param_1;
  iStack_4 = iVar1;
  FUN_00281260(&local_10,0x10);
  return iVar1;
}

