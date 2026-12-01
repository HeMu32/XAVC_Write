// FUN_00194dd8
// Ghidra VMA: 00194dd8; ELF VMA = Ghidra - 0x100000

void FUN_00194dd8(undefined2 param_1,undefined2 param_2,char *param_3)

{
  undefined2 local_28;
  undefined2 local_26;
  undefined1 local_24;
  undefined1 local_23;
  undefined1 local_22;
  undefined1 local_21;
  char acStack_20 [31];
  undefined1 local_1;
  
  local_24 = 5;
  local_23 = 0;
  local_22 = 0;
  local_21 = 0;
  local_28 = param_1;
  local_26 = param_2;
  if (param_3 != (char *)0x0) {
    strncpy(acStack_20,param_3,0x20);
  }
  local_1 = 0;
  FUN_00194b90(&local_28,0x28);
  return;
}

