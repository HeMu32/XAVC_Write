// ELF VMA: 0x18db9c; Ghidra VMA: 0028db9c

void FUN_0028db9c(undefined8 param_1,undefined8 param_2,int *param_3)

{
  undefined *puVar1;
  int iVar2;
  char acStack_80 [128];
  
  if (*param_3 == 1) {
    if ((char)param_3[2] == '\0') {
      iVar2 = snprintf(acStack_80,0x80,"%04d-%02d-%02dT%02d:%02d:%02dZ",(ulong)(uint)param_3[3],
                       (ulong)*(byte *)(param_3 + 4),(ulong)*(byte *)((long)param_3 + 0x11),
                       (ulong)*(byte *)((long)param_3 + 0x12),(ulong)*(byte *)((long)param_3 + 0x13)
                       ,(uint)*(byte *)(param_3 + 5));
    }
    else {
      puVar1 = &DAT_003de08c;
      if (*(char *)((long)param_3 + 0x15) != '\x01') {
        puVar1 = &DAT_003db058;
      }
      iVar2 = snprintf(acStack_80,0x80,"%04d-%02d-%02dT%02d:%02d:%02d%s%02d:%02d",
                       (ulong)(uint)param_3[3],(ulong)*(byte *)(param_3 + 4),
                       (ulong)*(byte *)((long)param_3 + 0x11),(ulong)*(byte *)((long)param_3 + 0x12)
                       ,(ulong)*(byte *)((long)param_3 + 0x13),(uint)*(byte *)(param_3 + 5),puVar1,
                       (uint)*(byte *)((long)param_3 + 0x16),(uint)*(byte *)((long)param_3 + 0x17));
    }
    FUN_00291dfc(param_2,acStack_80,iVar2);
    FUN_00291dfc(param_2,&DAT_003da53b,1);
    return;
  }
  return;
}

