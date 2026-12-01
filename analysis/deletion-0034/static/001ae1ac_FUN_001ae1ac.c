// FUN_001ae1ac
// Ghidra VMA: 001ae1ac; ELF VMA = Ghidra - 0x100000

undefined8 FUN_001ae1ac(undefined8 param_1,ushort *param_2)

{
  byte bVar1;
  istream *piVar2;
  string *psVar3;
  long local_380;
  long lStack_378;
  undefined8 local_370;
  undefined1 *local_368;
  undefined8 uStack_360;
  undefined1 local_358 [16];
  long local_348;
  long lStack_340;
  undefined1 auStack_328 [32];
  istream aiStack_308 [384];
  istream aiStack_188 [392];
  
  local_380 = 0;
  lStack_378 = 0;
  local_370 = 0;
  std::__cxx11::stringstream::stringstream((stringstream *)aiStack_188,param_1,0x18);
  local_368 = local_358;
  local_358[0] = 0;
  uStack_360 = 0;
  while (piVar2 = std::getline<char,std::char_traits<char>,std::allocator<char>>
                            (aiStack_188,(string *)&local_368,'/'),
        (*(uint *)(piVar2 + *(long *)(*(long *)piVar2 + -0x18) + 0x20) & 5) == 0) {
    FUN_0019ddf0(&local_380,(string *)&local_368);
  }
  psVar3 = (string *)FUN_001ac14c(&local_380,(lStack_378 - local_380 >> 5) + -1);
  std::__cxx11::string::string((string *)&local_348,psVar3);
  if ((byte)((*(byte *)(local_348 + lStack_340 + -5) & 0xdf) + 0xbf) < 0x1a) {
    std::__cxx11::string::substr((ulong)&local_348,lStack_340 - 0x10);
    std::__cxx11::istringstream::istringstream((istringstream *)aiStack_308,auStack_328,8);
    std::istream::operator>>(aiStack_308,param_2);
    std::__cxx11::istringstream::~istringstream((istringstream *)aiStack_308);
    std::__cxx11::string::_M_dispose();
    bVar1 = *(byte *)(local_348 + lStack_340 + -0x11);
    if (0x60 < bVar1) {
      bVar1 = bVar1 - 0x20;
    }
    *param_2 = *param_2 + 10000 + (bVar1 - 0x41) * 1000;
  }
  else {
    std::__cxx11::string::substr((ulong)&local_348,lStack_340 - 8);
    std::__cxx11::istringstream::istringstream((istringstream *)aiStack_308,auStack_328,8);
    std::istream::operator>>(aiStack_308,param_2);
    std::__cxx11::istringstream::~istringstream((istringstream *)aiStack_308);
    std::__cxx11::string::_M_dispose();
  }
  std::__cxx11::string::_M_dispose();
  std::__cxx11::string::_M_dispose();
  std::__cxx11::stringstream::~stringstream((stringstream *)aiStack_188);
  FUN_0019dce4(&local_380);
  return 0;
}

