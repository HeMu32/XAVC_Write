/* Export original MEDIAPRO compaction, root date and write/flush code. */
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import java.nio.file.Files;
import java.nio.file.Path;

public class TraceSdMediaProfileDelete extends GhidraScript {
    public void run() throws Exception {
        Path root = Path.of(getSourceFile().getAbsolutePath()).getParent().getParent();
        Path out = root.resolve("analysis/deletion-0036/mediapro-static");
        Files.createDirectories(out);
        long[] seeds = {0x183adcL, 0x18d120L, 0x18d950L, 0x18db9cL, 0x18ce40L,
                        0x191d4cL, 0x191dfcL, 0x192008L, 0x180e90L,
                        0x192834L, 0x192f30L, 0x192928L, 0x1940bcL, 0x1940d4L};
        DecompInterface dec = new DecompInterface();
        dec.openProgram(currentProgram);
        StringBuilder index = new StringBuilder("elf\tname\tbody_bytes\tcallees\n");
        int count = 0;
        for (long elf : seeds) {
            Function f = getFunctionAt(toAddr(elf + 0x100000L));
            if (f == null) {
                disassemble(toAddr(elf + 0x100000L));
                f = createFunction(toAddr(elf + 0x100000L), null);
            }
            if (f == null) throw new IllegalStateException("Missing seed " + Long.toHexString(elf));
            String base = f.getEntryPoint() + "_" +
                f.getName().replaceAll("[^A-Za-z0-9_.-]", "_");
            Path cfile = out.resolve(base + ".c"), afile = out.resolve(base + ".asm");
            if (Files.exists(cfile) || Files.exists(afile))
                throw new IllegalStateException("Refuse evidence overwrite " + base);
            DecompileResults result = dec.decompileFunction(f, 90, monitor);
            if (!result.decompileCompleted())
                throw new IllegalStateException(result.getErrorMessage());
            String header = "// ELF VMA: 0x" + Long.toHexString(elf) +
                "; Ghidra VMA: " + f.getEntryPoint() + "\n";
            Files.writeString(cfile, header + result.getDecompiledFunction().getC());
            StringBuilder asm = new StringBuilder(header);
            for (Instruction ins : currentProgram.getListing().getInstructions(f.getBody(), true)) {
                StringBuilder hex = new StringBuilder();
                for (byte b : ins.getBytes()) hex.append(String.format("%02x", b & 255));
                asm.append(ins.getAddress()).append(" ").append(hex).append(" ")
                   .append(ins).append("\n");
            }
            Files.writeString(afile, asm.toString());
            index.append(Long.toHexString(elf)).append("\t").append(f.getName(true))
                 .append("\t").append(f.getBody().getNumAddresses()).append("\t");
            for (Function child : f.getCalledFunctions(monitor))
                index.append(child.getEntryPoint()).append(":")
                     .append(child.getName(true)).append(";");
            index.append("\n");
            println("SD_MEDIAPRO_EXPORT " + f.getEntryPoint() + " " + f.getName(true));
            count++;
        }
        dec.dispose();
        Files.writeString(out.resolve("index.tsv"), index.toString());
        println("SD_MEDIAPRO_EXPORT_COUNT " + count);
    }
}
