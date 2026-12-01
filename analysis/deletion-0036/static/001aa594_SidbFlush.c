// mpr::SidbFlush
// ELF VMA: 0xaa594; Ghidra VMA: 001aa594

/* mpr::SidbFlush(void*) */

void mpr::SidbFlush(void *param_1)

{
  pthread_mutex_t *__mutex;
  uint uVar1;
  undefined *puVar2;
  undefined2 local_10;
  undefined2 local_e;
  undefined1 local_c;
  undefined1 local_b;
  undefined1 local_a;
  undefined1 local_9;
  uint local_8;
  
  local_e = 0xb00;
  local_c = 3;
  local_10 = 0x21b0;
  local_8 = (uint)param_1;
  local_b = 0;
  local_a = 0;
  local_9 = 0;
  FUN_001aa3f8(&local_10,0xc);
  uVar1 = *(uint *)((long)param_1 + 0x3c);
  local_e = 0xb01;
  local_c = 3;
  local_10 = 0x21b0;
  local_b = 0;
  local_a = 0;
  local_9 = 0;
  local_8 = uVar1;
  FUN_001aa3f8(&local_10,0xc);
  DAT_0047a474 = sidb::Flush(uVar1);
  puVar2 = PTR_s_editQueueLock_00401bf0;
  __mutex = (pthread_mutex_t *)(PTR_s_editQueueLock_00401bf0 + 8);
  pthread_mutex_lock(__mutex);
  pthread_cond_signal((pthread_cond_t *)(puVar2 + 0x38));
  pthread_mutex_unlock(__mutex);
  local_c = 3;
  local_10 = 0x21b0;
  local_e = 0xbff;
  local_b = 0;
  local_8 = DAT_0047a474;
  local_a = 0;
  local_9 = 0;
  FUN_001aa3f8(&local_10,0xc);
  return;
}

