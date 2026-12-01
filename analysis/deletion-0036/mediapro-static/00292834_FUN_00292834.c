// ELF VMA: 0x192834; Ghidra VMA: 00292834

void FUN_00292834(long param_1,void *param_2)

{
  uint uVar1;
  int iVar2;
  uint uVar3;
  long *plVar4;
  uint *puVar5;
  
  iVar2 = memcmp(param_2,"Material",9);
  if (iVar2 == 0) {
    if (*(undefined4 **)(param_1 + 0x38) != (undefined4 *)0x0) {
      plVar4 = *(long **)(param_1 + 0x40);
      if (plVar4 != (long *)0x0) {
        (**(code **)(*plVar4 + 0x10))
                  (plVar4,**(undefined4 **)(param_1 + 0x38),param_1 + 0xf680,
                   *(undefined4 *)(param_1 + 0x30));
      }
      puVar5 = *(uint **)(param_1 + 0x38);
      if (*puVar5 < 0x3a96) {
        uVar1 = *puVar5 + 1;
        *puVar5 = uVar1;
        uVar3 = FUN_002940d4(param_1 + 0x10);
        puVar5[(ulong)uVar1 + 8] = uVar3;
      }
      else {
        *(undefined1 *)(puVar5 + 1) = 1;
      }
    }
    *(undefined4 *)(param_1 + 0x28) = 4;
  }
  return;
}

