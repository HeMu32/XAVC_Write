// FUN_002872f0
// Ghidra VMA: 002872f0; ELF VMA = Ghidra - 0x100000

int FUN_002872f0(long *param_1,long param_2,uint param_3)

{
  uint uVar1;
  uint uVar2;
  uint uVar3;
  long lVar4;
  int iVar5;
  int iVar6;
  long lVar7;
  uint uVar8;
  ulong uVar9;
  uint *__s;
  undefined8 *__s_00;
  code *pcVar10;
  ulong uVar11;
  uint uVar12;
  ulong uVar13;
  undefined4 local_644;
  uint local_640 [100];
  uint local_4b0 [100];
  undefined8 local_320;
  undefined8 uStack_318;
  undefined8 local_310;
  undefined8 uStack_308;
  undefined8 local_300;
  undefined8 uStack_2f8;
  undefined8 local_2f0;
  undefined4 local_2e8;
  undefined2 local_2e4;
  undefined1 local_2e2;
  
  __s = local_4b0;
  uVar13 = 0;
  memset(local_640,0,400);
  uVar11 = 0;
  memset(__s,0,400);
  uVar9 = 0;
  while( true ) {
    uVar12 = (uint)uVar13;
    if (uVar9 == param_3) break;
    uVar3 = *(int *)(param_2 + uVar9 * 4) - 1;
    if (uVar3 < 9999) {
      local_640[uVar11] = uVar3;
      uVar11 = (ulong)((int)uVar11 + 1);
      if (*(char *)((long)param_1 + (ulong)uVar3 * 0x44 + 0x68) != '\0') {
        __s[uVar13] = *(uint *)((long)param_1 + (ulong)uVar3 * 0x44 + 0x6c);
        uVar13 = (ulong)(uVar12 + 1);
      }
    }
    uVar9 = uVar9 + 1;
  }
  if (uVar12 != 0) {
    if (uVar12 == 1) {
      local_640[uVar11] = local_4b0[0] + (int)param_1[0x15f8d];
      uVar11 = (ulong)((int)uVar11 + 1);
    }
    else {
      uVar3 = uVar12 - 2;
      for (uVar8 = uVar3; uVar8 != 0xffffffff; uVar8 = uVar8 - 1) {
        lVar7 = 0;
        do {
          uVar1 = *(uint *)((long)__s + lVar7 + (ulong)uVar3 * 4);
          uVar2 = *(uint *)((long)__s + lVar7 + (ulong)(uVar12 - 1) * 4);
          if (uVar2 < uVar1) {
            *(uint *)((long)__s + lVar7 + (ulong)uVar3 * 4) = uVar2;
            *(uint *)((long)__s + lVar7 + (ulong)(uVar12 - 1) * 4) = uVar1;
          }
          lVar7 = lVar7 + -4;
        } while (lVar7 != (ulong)uVar8 * -4 + -4);
      }
      lVar4 = param_1[0x15f8d];
      lVar7 = 0;
      do {
        uVar3 = (int)lVar4 + __s[lVar7];
        if (local_640[(int)uVar11 - 1] < uVar3) {
          local_640[uVar11] = uVar3;
          uVar11 = (ulong)((int)uVar11 + 1);
        }
        lVar7 = lVar7 + 1;
      } while ((uint)lVar7 < uVar12);
    }
  }
  iVar5 = 0x6c;
  if ((uint)uVar11 <= *(uint *)(param_1 + 0x15f8e)) {
    iVar5 = (**(code **)(*(long *)param_1[1] + 0x48))((long *)param_1[1],local_640,uVar11,1);
    if (iVar5 == 0) {
      (**(code **)(*param_1 + 0xa8))(param_1);
      if (uVar12 == 0) {
        local_644 = 0;
        __s_00 = (undefined8 *)0x0;
        uVar13 = 0;
        __s = (uint *)0x0;
        pcVar10 = *(code **)(*param_1 + 800);
      }
      else {
        __s_00 = &local_320;
        memset(__s_00,0,800);
        (**(code **)(*param_1 + 0x328))(param_1,__s,uVar13,param_3,__s_00,&local_644);
        pcVar10 = *(code **)(*param_1 + 800);
      }
      (*pcVar10)(param_1,param_2,param_3,__s,uVar13,__s_00,local_644);
      for (uVar9 = 0; uVar11 != uVar9; uVar9 = uVar9 + 1) {
        FUN_002872a0(param_1,local_640[uVar9]);
      }
      if (*(char *)((long)param_1 + 0xafc74) == '\0') {
        local_320 = 0;
        uStack_318 = 0;
        local_310 = 0;
        uStack_308 = 0;
        local_300 = 0;
        uStack_2f8 = 0;
        local_2e4 = 0;
        local_2e2 = 0;
        local_2f0 = 0;
        local_2e8 = 0;
        (**(code **)(*param_1 + 0x118))(param_1,&local_320);
        iVar6 = (**(code **)(*(long *)param_1[1] + 0x50))((long *)param_1[1],&local_320);
        if (iVar6 == 0) {
          *(undefined1 *)((long)param_1 + 0xafc74) = 1;
        }
      }
    }
  }
  return iVar5;
}

