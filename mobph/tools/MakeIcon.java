import javax.imageio.ImageIO;
import java.awt.Color;
import java.awt.Font;
import java.awt.FontMetrics;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.File;

public class MakeIcon {
    public static void main(String[] args) throws Exception {
        if (args.length < 1) {
            System.err.println("Usage: MakeIcon <output.png>");
            System.exit(1);
        }
        int size = 256;
        BufferedImage img = new BufferedImage(size, size, BufferedImage.TYPE_INT_ARGB);
        Graphics2D g = img.createGraphics();
        g.setRenderingHint(RenderingHints.KEY_ANTIALIASING,
                           RenderingHints.VALUE_ANTIALIAS_ON);
        g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,
                           RenderingHints.VALUE_TEXT_ANTIALIAS_ON);

        g.setColor(new Color(0x1E, 0x40, 0xA0));
        g.fillRoundRect(8, 8, size - 16, size - 16, 60, 60);

        g.setColor(Color.WHITE);
        g.setFont(new Font("SansSerif", Font.BOLD, 170));
        FontMetrics fm = g.getFontMetrics();
        String m = "M";
        int x = (size - fm.stringWidth(m)) / 2;
        int y = (size - fm.getHeight()) / 2 + fm.getAscent() - 8;
        g.drawString(m, x, y);

        g.dispose();
        ImageIO.write(img, "png", new File(args[0]));
        System.out.println("OK");
    }
}