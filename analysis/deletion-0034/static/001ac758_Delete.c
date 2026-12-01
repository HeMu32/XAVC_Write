// mpr::Delete
// Ghidra VMA: 001ac758; ELF VMA = Ghidra - 0x100000

/* mpr::Delete(unsigned int, unsigned int, mpr::ContentsList const&, bool*, mpr::DeleteTarget) */

undefined8
mpr::Delete(uint param_1,undefined4 param_2,ContentsList *param_3,undefined8 param_4,uint param_5)

{
  undefined *__mutex;
  int iVar1;
  undefined4 local_20;
  undefined4 local_1c;
  uint local_18;
  undefined4 uStack_14;
  undefined8 local_10;
  uint local_8;
  
  local_10 = CONCAT44((int)param_4,(int)param_3);
  local_20 = 0x10021b0;
  local_1c = 1;
  local_18 = param_1;
  uStack_14 = param_2;
  FUN_001aa3f8(&local_20,0x18);
  local_20 = 0x10121b0;
  local_1c = 3;
  local_18 = param_5;
  FUN_001aa3f8(&local_20,0xc);
  local_20 = 0x40;
  local_1c = param_2;
  local_10 = param_4;
  local_8 = param_5;
  ContentsList::Size(param_3,&local_18);
  FUN_001aa3f8(&local_20,0x20);
  blog::DeleteInParam::DbgPrint();
  ContentsList::DbgPrint();
  __mutex = PTR_g_integApiMutex_00401418;
  pthread_mutex_lock((pthread_mutex_t *)PTR_g_integApiMutex_00401418);
  iVar1 = GetContensSize(param_3);
  EditEnqueue(param_3,0,param_4,param_1,param_5,iVar1 == 1,0);
  pthread_mutex_unlock((pthread_mutex_t *)__mutex);
  local_20 = 0x41;
  local_1c = 0;
  FUN_001aa3f8(&local_20,8);
  local_20 = 0x1ff21b0;
  local_1c = 3;
  local_18 = 0;
  FUN_001aa3f8(&local_20,0xc);
  return 0;
}

