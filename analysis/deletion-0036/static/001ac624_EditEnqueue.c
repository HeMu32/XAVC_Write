// mpr::EditEnqueue
// ELF VMA: 0xac624; Ghidra VMA: 001ac624

/* mpr::EditEnqueue(mpr::ContentsList const&, mpr::EditType, bool*, unsigned int, int, bool, int) */

void mpr::EditEnqueue(undefined8 param_1,undefined4 param_2,undefined8 param_3,undefined4 param_4,
                     undefined4 param_5,undefined4 param_6,undefined4 param_7)

{
  undefined2 local_50;
  undefined2 local_4e;
  undefined1 local_4c;
  undefined1 local_4b;
  undefined1 local_4a;
  undefined1 local_49;
  undefined4 local_48;
  undefined1 local_44;
  undefined1 local_43;
  undefined1 local_42;
  undefined1 local_41;
  ulong local_40;
  undefined4 local_38;
  undefined4 uStack_34;
  undefined8 local_30;
  undefined1 local_28;
  undefined8 local_20;
  undefined4 local_18;
  undefined4 local_14;
  undefined4 local_10;
  undefined *local_8;
  
  local_38 = (undefined4)param_3;
  local_44 = 1;
  local_40 = CONCAT44(param_2,(int)param_1);
  local_48 = 0x70021b0;
  local_43 = 0;
  local_42 = 0;
  local_41 = 0;
  uStack_34 = param_4;
  FUN_001aa3f8((exec_t *)&local_48,0x18);
  local_40 = CONCAT44(param_6,param_5) & 0xffffffffff;
  local_44 = 2;
  local_48 = 0x70121b0;
  local_43 = 0;
  local_42 = 0;
  local_41 = 0;
  FUN_001aa3f8((exec_t *)&local_48,0x10);
  local_28 = (undefined1)param_6;
  local_8 = PTR_Edit_00402200;
  local_14 = 0xffffffff;
  local_20 = 0;
  local_18 = 0;
  local_48 = param_4;
  local_40 = param_1;
  local_38 = param_2;
  uStack_34 = param_5;
  local_30 = param_3;
  local_10 = param_7;
  execqueue<mpr::execEdit_t>::exec
            (*(execqueue<mpr::execEdit_t> **)PTR_sp_execEdit_00402918,(exec_t *)&local_48);
  local_50 = 0x21b0;
  local_4b = 0;
  local_4c = 4;
  local_4a = 0;
  local_4e = 0x7ff;
  local_49 = 0;
  FUN_001aa3f8(&local_50,8);
  return;
}

