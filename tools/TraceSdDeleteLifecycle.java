/*
 * Export deletion dispatch, post-delete date selection and flush evidence.
 * Run in the existing read-only mpr project; keep prior exports untouched.
 */
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.symbol.Reference;
import java.nio.file.Files;
import java.nio.file.Path;

public class TraceSdDeleteLifecycle extends GhidraScript {
    public void run() throws Exception {
        Path root = Path.of(getSourceFile().getAbsolutePath()).getParent().getParent();
        Path out = root.resolve("analysis/deletion-0036/static");
        Files.createDirectories(out);
        long[] seeds = {0xac624L, 0xac758L, 0xacd98L, 0xb4120L, 0xb1f8cL,
                        0xb0b4cL, 0xaa594L, 0x290bc4L, 0x2a8760L,
                        0x294924L, 0x295070L, 0x2949fcL, 0x28a9a4L,
                        0x28f550L, 0xaa87cL};
        DecompInterface dec = new DecompInterface();
        dec.openProgram(currentProgram);
        StringBuilder index = new StringBuilder("elf\tghidra\tname\tbody_bytes\tcallees\n");
        StringBuilder refs = new StringBuilder("target_elf\tfrom_ghidra\ttype\tcaller\n");
        int count = 0;
        for (long elf : seeds) {
            Function f = getFunctionAt(toAddr(elf + 0x100000L));
            if (f == null) throw new IllegalStateException("Missing seed " + Long.toHexString(elf));
            String base = f.getEntryPoint() + "_" +
                f.getName().replaceAll("[^A-Za-z0-9_.-]", "_");
            Path cfile = out.resolve(base + ".c"), afile = out.resolve(base + ".asm");
            if (Files.exists(cfile) || Files.exists(afile))
                throw new IllegalStateException("Refuse evidence overwrite " + base);
            DecompileResults result = dec.decompileFunction(f, 90, monitor);
            if (!result.decompileCompleted())
                throw new IllegalStateException("Decompiler failure: " + result.getErrorMessage());
            String header = "// " + f.getName(true) + "\n// ELF VMA: 0x" +
                Long.toHexString(elf) + "; Ghidra VMA: " + f.getEntryPoint() + "\n";
            Files.writeString(cfile, header + result.getDecompiledFunction().getC());
            StringBuilder asm = new StringBuilder(header);
            for (Instruction ins : currentProgram.getListing().getInstructions(f.getBody(), true)) {
                StringBuilder hex = new StringBuilder();
                for (byte b : ins.getBytes()) hex.append(String.format("%02x", b & 255));
                asm.append(ins.getAddress()).append(" ").append(hex).append(" ")
                   .append(ins).append("\n");
            }
            Files.writeString(afile, asm.toString());
            index.append(Long.toHexString(elf)).append("\t").append(f.getEntryPoint())
                 .append("\t").append(f.getName(true)).append("\t")
                 .append(f.getBody().getNumAddresses()).append("\t");
            for (Function child : f.getCalledFunctions(monitor))
                index.append(child.getEntryPoint()).append(":")
                     .append(child.getName(true)).append(";");
            index.append("\n");
            for (Reference ref : getReferencesTo(f.getEntryPoint())) {
                Function caller = getFunctionContaining(ref.getFromAddress());
                refs.append(Long.toHexString(elf)).append("\t").append(ref.getFromAddress())
                    .append("\t").append(ref.getReferenceType()).append("\t")
                    .append(caller == null ? "" : caller.getName(true)).append("\n");
            }
            println("SD_LIFECYCLE_EXPORT " + f.getEntryPoint() + " " + f.getName(true));
            count++;
        }
        dec.dispose();
        Files.writeString(out.resolve("index.tsv"), index.toString());
        Files.writeString(out.resolve("xrefs.tsv"), refs.toString());
        println("SD_LIFECYCLE_EXPORT_COUNT " + count);
    }
}
