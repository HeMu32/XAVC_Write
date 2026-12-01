// FUN_001b0740
// Ghidra VMA: 001b0740; ELF VMA = Ghidra - 0x100000

void FUN_001b0740(long *param_1,undefined8 *param_2)

{
  undefined8 *puVar1;
  undefined8 *puVar2;
  undefined8 *puVar3;
  undefined8 uVar4;
  ulong uVar5;
  undefined8 *puVar6;
  undefined8 *puVar7;
  long lVar8;
  undefined8 *puVar9;
  ulong uVar10;
  
  puVar6 = (undefined8 *)param_1[1];
  if (puVar6 != (undefined8 *)param_1[2]) {
    if (puVar6 != (undefined8 *)0x0) {
      uVar4 = param_2[1];
      *puVar6 = *param_2;
      puVar6[1] = uVar4;
    }
    param_1[1] = (long)(puVar6 + 2);
    return;
  }
  uVar5 = param_1[1] - *param_1 >> 4;
  uVar10 = uVar5;
  if (uVar5 == 0) {
    uVar10 = 1;
  }
  uVar10 = uVar5 + uVar10;
  if (uVar10 < 0x1000000000000000 && uVar5 <= uVar10) {
    puVar6 = (undefined8 *)0x0;
    if (uVar10 == 0) goto LAB_001b06c8;
  }
  else {
    uVar10 = 0xfffffffffffffff;
  }
  puVar6 = operator_new(uVar10 << 4);
LAB_001b06c8:
  puVar2 = (undefined8 *)*param_1;
  puVar3 = (undefined8 *)param_1[1];
  lVar8 = (long)puVar3 - (long)puVar2;
  puVar1 = (undefined8 *)((long)puVar6 + lVar8);
  puVar7 = puVar6;
  puVar9 = puVar2;
  if (puVar1 != (undefined8 *)0x0) {
    uVar4 = param_2[1];
    *puVar1 = *param_2;
    puVar1[1] = uVar4;
  }
  for (; puVar3 != puVar9; puVar9 = puVar9 + 2) {
    if (puVar7 != (undefined8 *)0x0) {
      uVar4 = puVar9[1];
      *puVar7 = *puVar9;
      puVar7[1] = uVar4;
    }
    puVar7 = puVar7 + 2;
  }
  if (puVar2 != (undefined8 *)0x0) {
    operator_delete(puVar2);
  }
  *param_1 = (long)puVar6;
  param_1[1] = (long)puVar6 + lVar8 + 0x10;
  param_1[2] = (long)(puVar6 + uVar10 * 2);
  return;
}

