// mpr::DeleteMovie
// Ghidra VMA: 001b0b4c; ELF VMA = Ghidra - 0x100000

/* mpr::DeleteMovie(unsigned int, unsigned int, mpr::DeleteTarget, bool, sidb::recordInfo&) */

undefined8
mpr::DeleteMovie(uint param_1,uint param_2,undefined8 param_3,char param_4,recordInfo *param_5)

{
  ushort uVar1;
  bool bVar2;
  int iVar3;
  undefined4 uVar4;
  uint uVar5;
  undefined8 uVar6;
  undefined8 *puVar7;
  undefined8 *local_cc0;
  undefined8 *local_cb8;
  undefined8 local_cb0;
  undefined8 local_ca8 [4];
  undefined1 *local_c88;
  long local_c80;
  undefined1 local_c78 [16];
  undefined1 *local_c68;
  long local_c60;
  undefined1 local_c58 [16];
  undefined4 local_c48;
  undefined1 local_c44;
  recordInfo *local_c28;
  recordInfo *local_c20;
  
  local_c28 = param_5 + 0xc0;
  local_cc0 = (undefined8 *)0x0;
  local_cb8 = (undefined8 *)0x0;
  local_cb0 = 0;
  local_c20 = param_5 + 0xc1;
  FUN_001b0740(&local_cc0,(string *)&local_c28);
  local_c28 = param_5 + 0x1c7;
  local_c20 = param_5 + 0x1c8;
  bVar2 = true;
  FUN_001b0740(&local_cc0,(string *)&local_c28);
  local_c28 = param_5 + 0x3d5;
  local_c20 = param_5 + 0x3d6;
  FUN_001b0740(&local_cc0,(string *)&local_c28);
  local_c28 = param_5 + 0x2ce;
  local_c20 = param_5 + 0x2cf;
  FUN_001b0740(&local_cc0,(string *)&local_c28);
  FUN_001aa364((string *)local_ca8,param_5 + 0xc1);
  puVar7 = local_cc0;
  do {
    if (local_cb8 == puVar7) {
      local_c88 = local_c78;
      local_c80 = 0;
      local_c68 = local_c58;
      local_c78[0] = 0;
      local_c58[0] = 0;
      local_c60 = 0;
      uVar4 = msidconv::GetSlotID((msidconv *)PTR_g_msidconv_00401cd8,param_1);
      std::__cxx11::string::string((string *)&local_c28,(string *)local_ca8);
      ConvClipFilePathToTakeFilePath(uVar4,(string *)&local_c28,&local_c88,&local_c68);
      std::__cxx11::string::_M_dispose();
      if ((local_c80 != 0) &&
         (iVar3 = Fsys_FindFirst(local_c88,0xffffff80,(string *)&local_c28), iVar3 == 0)) {
        Fsys_Remove(local_c88);
      }
      if ((local_c60 != 0) &&
         (iVar3 = Fsys_FindFirst(local_c68,0xffffff80,(string *)&local_c28), iVar3 == 0)) {
        Fsys_Remove(local_c68);
      }
      if (*(int *)(param_5 + 0x614) == 2) {
        uVar1 = *(ushort *)(param_5 + 0x1a);
        local_c44 = 0;
        local_c48 = 0;
        if ((uVar1 - 0x2711 & 0xffff) < 25999) {
          snprintf((char *)&local_c48,5,"%c%03d",
                   (ulong)(byte)((char)((int)(uVar1 - 10000) / 1000) + 0x41),(ulong)(uVar1 % 1000));
        }
        uVar4 = msidconv::GetSlotID((msidconv *)PTR_g_msidconv_00401cd8,param_1);
        uVar5 = local_c48 & 0xff;
        iVar3 = atoi((char *)((long)&local_c48 + 1));
        FUN_00226a98(uVar4,uVar5,iVar3);
      }
      else {
        uVar6 = msidconv::GetSlotID((msidconv *)PTR_g_msidconv_00401cd8,param_1);
        FUN_002269dc(uVar6,*(undefined2 *)(param_5 + 0x1a));
      }
      if (bVar2) {
        sidb::Delete(0xffffffff,param_2,false,true);
      }
      else {
        sidb::Update(0xffffffff,param_5,true,true);
      }
      uVar4 = msidconv::GetSlotID((msidconv *)PTR_g_msidconv_00401cd8,param_1);
      FUN_001aa364(&local_c48,local_ca8[0]);
      uVar6 = 0;
      DeleteMediaProfileClip(uVar4,&local_c48);
      std::__cxx11::string::_M_dispose();
      std::__cxx11::string::_M_dispose();
      std::__cxx11::string::_M_dispose();
LAB_001b0da8:
      std::__cxx11::string::_M_dispose();
      if (local_cc0 != (undefined8 *)0x0) {
        operator_delete(local_cc0);
      }
      return uVar6;
    }
    if (*(char *)*puVar7 != '\0') {
      iVar3 = Fsys_Remove(puVar7[1]);
      if (iVar3 != 0) {
        if (iVar3 != -0x7fffffaf) {
          if (iVar3 == -0x7fffff7f) {
            bVar2 = false;
            goto LAB_001b0c54;
          }
          uVar6 = 0xb;
          goto LAB_001b0da8;
        }
        if (param_4 != '\0') {
          uVar6 = 4;
          goto LAB_001b0da8;
        }
      }
      *(undefined1 *)*puVar7 = 0;
      *(undefined1 *)puVar7[1] = 0;
    }
LAB_001b0c54:
    puVar7 = puVar7 + 2;
  } while( true );
}

