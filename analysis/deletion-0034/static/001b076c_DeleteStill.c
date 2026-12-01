// mpr::DeleteStill
// Ghidra VMA: 001b076c; ELF VMA = Ghidra - 0x100000

/* mpr::DeleteStill(unsigned int, unsigned int, mpr::DeleteTarget, sidb::recordInfo&, bool, bool&)
    */

undefined4
mpr::DeleteStill(uint param_1,uint param_2,int param_3,recordInfo *param_4,char param_5,
                byte *param_6)

{
  int iVar1;
  undefined4 uVar2;
  undefined8 *puVar3;
  string *psVar4;
  char *pcVar5;
  undefined8 uVar6;
  byte bVar7;
  undefined8 *puVar8;
  undefined8 *local_d00;
  undefined8 *local_cf8;
  undefined8 local_cf0;
  char *local_ce8;
  long local_ce0;
  char local_cd8 [16];
  undefined1 *local_cc8;
  undefined8 local_cc0;
  undefined1 local_cb8 [16];
  char acStack_ca8 [32];
  string asStack_c88 [32];
  undefined1 auStack_c68 [32];
  undefined8 local_c48 [4];
  recordInfo *local_c28;
  recordInfo *local_c20;
  
  *param_6 = 1;
  local_c28 = param_4 + 0x3d5;
  local_c20 = param_4 + 0x3d6;
  local_d00 = (undefined8 *)0x0;
  local_cf8 = (undefined8 *)0x0;
  local_cf0 = 0;
  FUN_001b0740(&local_d00,(string *)&local_c28);
  if (param_3 == 0) {
    local_c28 = param_4 + 0xc0;
    local_c20 = param_4 + 0xc1;
    FUN_001b0740(&local_d00,(string *)&local_c28);
    local_c28 = param_4 + 0x1c7;
    local_c20 = param_4 + 0x1c8;
    FUN_001b0740(&local_d00,(string *)&local_c28);
    local_c28 = param_4 + 0x2ce;
    local_c20 = param_4 + 0x2cf;
    FUN_001b0740(&local_d00,(string *)&local_c28);
  }
  local_ce8 = local_cd8;
  local_ce0 = 0;
  local_cc8 = local_cb8;
  local_cd8[0] = '\0';
  local_cb8[0] = 0;
  local_cc0 = 0;
  puVar8 = local_d00;
  do {
    puVar3 = puVar8;
    puVar8 = local_d00;
    if (local_cf8 == puVar3) goto LAB_001b0980;
    puVar8 = puVar3 + 2;
  } while (*(char *)*puVar3 == '\0');
  std::__cxx11::string::operator=((string *)&local_ce8,(char *)puVar3[1]);
  std::__cxx11::string::substr((ulong)&local_ce8,0);
  std::__cxx11::string::operator=((string *)&local_cc8,(string *)&local_c28);
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::substr((ulong)&local_ce8,0);
  psVar4 = (string *)std::__cxx11::string::append(acStack_ca8);
  std::__cxx11::string::string(asStack_c88,psVar4);
  std::__cxx11::string::substr((ulong)&local_ce8,local_ce0 - 8);
  FUN_001ac06c(local_c48,asStack_c88,auStack_c68);
  psVar4 = (string *)std::__cxx11::string::append((char *)local_c48);
  std::__cxx11::string::string((string *)&local_c28,psVar4);
  std::__cxx11::string::operator=((string *)&local_ce8,(string *)&local_c28);
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::_M_dispose();
  puVar8 = local_d00;
LAB_001b0980:
  do {
    if (puVar8 == local_cf8) break;
    if (*(char *)*puVar8 != '\0') {
      iVar1 = Fsys_Remove(puVar8[1]);
      if (iVar1 != 0) {
        if (iVar1 != -0x7fffffaf) {
          *param_6 = 0;
          if (iVar1 == -0x7fffff7f) goto LAB_001b09bc;
          goto LAB_001b0a28;
        }
        if (param_5 != '\0') {
          *param_6 = 0;
          uVar2 = 4;
          goto LAB_001b09dc;
        }
      }
      *(undefined1 *)*puVar8 = 0;
      *(undefined1 *)puVar8[1] = 0;
    }
LAB_001b09bc:
    puVar8 = puVar8 + 2;
  } while( true );
  if (param_3 == 0) {
    if (*param_6 == 0) {
      iVar1 = sidb::Update(0xffffffff,param_4,true,true);
    }
    else {
      iVar1 = sidb::Delete(0xffffffff,param_2,false,true);
    }
    if (iVar1 == 0) {
      bVar7 = (byte)param_4[0x61c] >> 3 & 1;
      if (((byte)param_4[0x61c] >> 3 & 1) == 0) {
        bVar7 = 1;
      }
      else {
        pcVar5 = local_ce8;
        while (iVar1 = FindDcfFile(pcVar5,(FSYSFINDINFO *)&local_c28), iVar1 == 0) {
          std::__cxx11::string::string((string *)local_c48,(string *)&local_cc8);
          std::__cxx11::string::append((char *)local_c48);
          iVar1 = Fsys_Remove(local_c48[0]);
          if (iVar1 == -0x7fffff7f) {
            bVar7 = 0;
          }
          else if (iVar1 != 0) {
            std::__cxx11::string::_M_dispose();
            goto LAB_001b0a28;
          }
          std::__cxx11::string::_M_dispose();
          pcVar5 = (char *)0x0;
        }
        if (iVar1 == 0xb) {
LAB_001b0a28:
          uVar2 = 0xb;
          goto LAB_001b09dc;
        }
      }
      if ((bVar7 & *param_6) != 0) {
        uVar6 = msidconv::GetSlotID((msidconv *)PTR_g_msidconv_00401cd8,param_1);
        uVar2 = FUN_00224594(uVar6,*(undefined2 *)(param_4 + 0x18),*(undefined2 *)(param_4 + 0x1a));
        goto LAB_001b09dc;
      }
LAB_001b0a8c:
      uVar2 = 0;
      goto LAB_001b09dc;
    }
  }
  else {
    *param_6 = 0;
    iVar1 = sidb::Update(0xffffffff,param_4,true,true);
    if (iVar1 == 0) goto LAB_001b0a8c;
  }
  uVar2 = 2;
LAB_001b09dc:
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::_M_dispose();
  if (local_d00 != (undefined8 *)0x0) {
    operator_delete(local_d00);
  }
  return uVar2;
}

