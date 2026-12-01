// ELF VMA: 0x1940d4; Ghidra VMA: 002940d4

int FUN_002940d4(long param_1)

{
  int iVar1;
  int iVar2;
  
  iVar1 = XML_GetCurrentByteIndex(*(undefined8 *)(param_1 + 0x10));
  iVar2 = XML_GetCurrentByteCount(*(undefined8 *)(param_1 + 0x10));
  return iVar2 + iVar1;
}

