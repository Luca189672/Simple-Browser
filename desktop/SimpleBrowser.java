import javafx.animation.*;
import javafx.application.*;
import javafx.concurrent.Worker;
import javafx.geometry.*;
import javafx.scene.*;
import javafx.scene.control.*;
import javafx.scene.image.Image;
import javafx.scene.input.*;
import javafx.scene.layout.*;
import javafx.scene.web.*;
import javafx.stage.*;
import javafx.util.Duration;

import java.net.URI;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

/** WebKit desktop preview. No Java object is exposed to web content. */
public final class SimpleBrowser extends Application {
    static final String NAME = "Simple Browser";
    static final Map<String,String> SEARCH = Map.of(
        "!gh","https://github.com/search?q=", "!w","https://de.wikipedia.org/w/index.php?search=",
        "!yt","https://www.youtube.com/results?search_query=",
        "!maps","https://www.google.com/maps/search/?api=1&query=",
        "!img","https://www.google.com/search?udm=2&q=");
    static String target(String input) {
        String s = input.strip();
        if (s.isEmpty()) return "";
        String[] parts = s.split("\\s+",2);
        String prefix = SEARCH.get(parts[0].toLowerCase(Locale.ROOT));
        if (prefix != null && parts.length==2) return prefix + encode(parts[1]);
        if (s.matches("(?i)^https?://.*")) {
            try {
                URI u = URI.create(s.replace(" ", "%20"));
                return u.getHost()!=null && u.getRawUserInfo()==null ? u.toASCIIString() : "";
            } catch (IllegalArgumentException ex) { return ""; }
        }
        if (s.contains("://") || s.startsWith("/") || s.matches("^[a-zA-Z]:[\\\\/].*")) return "";
        if (!s.matches(".*\\s.*")) {
            try {
                URI u = URI.create("https://" + s);
                String host = u.getHost();
                if (host!=null && u.getRawUserInfo()==null && (host.contains(".") || host.equals("localhost") || host.contains(":"))) {
                    if (u.getPort()>0 && (host.equals("localhost") || host.equals("127.0.0.1")))
                        return "http://"+s;
                    return u.toASCIIString();
                }
            } catch (IllegalArgumentException ignored) {}
        }
        return "https://www.google.com/search?udm=14&q=" + encode(s);
    }
    static String encode(String text) { return URLEncoder.encode(text,StandardCharsets.UTF_8); }
    static boolean web(String s) { return s!=null && (s.startsWith("https://") || s.startsWith("http://")); }
    static void copy(String text) {
        var c = new ClipboardContent(); c.putString(text); Clipboard.getSystemClipboard().setContent(c);
    }

    private Stage stage;
    private final TextField address = new TextField();
    private final StackPane page = new StackPane();
    private final HBox strip = new HBox(3);
    private final ScrollPane tabs = new ScrollPane(strip);
    private final ArrayList<Site> sites = new ArrayList<>();
    private final ArrayDeque<String> closed = new ArrayDeque<>();
    private final Timeline clock = new Timeline(new KeyFrame(Duration.seconds(5), e -> sleep(false)));
    private Site active;
    private Button back, forward, refresh;
    private boolean writing;
    private double anchorX, anchorY;
    private final Path folder = Path.of(System.getProperty("user.home"),".simple-browser");
    private Button button(String text,String tip,Runnable fn,String style) {
        Button b = new Button(text);
        b.getStyleClass().add(style);
        b.setAccessibleText(tip); b.setTooltip(new Tooltip(tip)); b.setFocusTraversable(false);
        b.setOnAction(e -> fn.run());
        return b;
    }
    private void write(String value) {
        writing=true;
        address.setText(value);
        address.positionCaret(0);
        writing=false;
    }
    private void sync() {
        if (active==null) return;
        WebHistory h=active.view==null ? null : active.view.getEngine().getHistory();
        back.setDisable(h==null || h.getCurrentIndex()<1);
        forward.setDisable(h==null || h.getCurrentIndex()+1>=h.getEntries().size());
        refresh.setDisable(active.url.isEmpty());
        refresh.setText(active.busy() ? "×" : "↻");
        stage.setTitle(active.url.isEmpty()?NAME:active.caption()+" — "+NAME);
        if (!address.isFocused() || active.draft.isEmpty()) write(active.url);
    }
    private final class Site {
        String url="", title="", draft="", nickname="";
        WebView view;
        double zoom=1;
        long lastUsed=System.nanoTime();
        boolean keep;
        final HBox header=new HBox(5);
        final Label label=new Label();
        Site() {
            label.setMaxWidth(Double.MAX_VALUE); label.setMinWidth(0);
            HBox.setHgrow(label,Priority.ALWAYS);
            header.setAlignment(Pos.CENTER_LEFT); header.getStyleClass().add("tab");
            header.getChildren().addAll(label,button("×","Tab schließen",()->close(this),"close"));
            header.setOnMouseClicked(e -> {
                if (e.getButton()==MouseButton.MIDDLE) close(this);
                else if (e.getButton()==MouseButton.PRIMARY && sites.contains(this)) select(this);
            });
            header.setOnContextMenuRequested(e -> menu(this).show(header,e.getScreenX(),e.getScreenY()));
            render();
        }
        String caption() {
            if (!nickname.isEmpty()) return nickname;
            if (!title.isEmpty()) return title;
            if (!url.isEmpty()) {
                try { return Objects.toString(URI.create(url).getHost(),"Seite"); }
                catch (Exception ex) {return "Seite";}
            }
            return "Neuer Tab";
        }
        boolean busy() {return view!=null && view.getEngine().getLoadWorker().isRunning();}
        void render() {
            label.setText((view==null && !url.isEmpty()?"☾  ":"")+caption());
            if (this==active) sync();
        }
        WebEngine build() {
            if (view!=null) return view.getEngine();
            view=new WebView();
            view.setZoom(zoom);
            WebEngine engine=view.getEngine();
            engine.setUserDataDirectory(folder.resolve("web").toFile());
            engine.getHistory().setMaxSize(30);
            engine.setCreatePopupHandler(features -> null);
            engine.locationProperty().addListener((o,old,s) -> {
                if (!owns(engine)) return;
                if (web(s)) {url=s; title=""; render();}
                else if (s!=null && !s.isEmpty() && !s.equals("about:blank")) {
                    engine.getLoadWorker().cancel();
                    title="Adresse nicht unterstützt"; render();
                }
            });
            engine.titleProperty().addListener((o,old,s) -> {
                if (owns(engine)) {title=Objects.toString(s,""); render();}
            });
            engine.getLoadWorker().stateProperty().addListener((o,old,state) -> {
                if (!owns(engine)) return;
                if (state==Worker.State.SUCCEEDED) {
                    try {engine.executeScript("""
                        window.__simpleEdited=false;
                        for(const type of ['input','change']) addEventListener(type,
                            e=>{if(e.isTrusted)window.__simpleEdited=true},true);
                        """);} catch(RuntimeException ignored) {}
                }
                if (state==Worker.State.FAILED) title="Laden fehlgeschlagen";
                render();
            });
            if (this==active) page.getChildren().setAll(view);
            return engine;
        }
        boolean owns(WebEngine engine) {return view!=null && view.getEngine()==engine;}
        void open(String dest) {
            if (!web(dest)) return;
            draft=""; url=dest; title="";
            build().load(dest);
            if (this==active) view.requestFocus();
            render();
        }
        void drop() {
            if (view==null) return;
            WebView previous=view;
            view=null;
            previous.getEngine().getLoadWorker().cancel();
            previous.getEngine().load(null);
            render();
        }
        void sleepIfSafe(boolean now) {
            if (this==active || keep || view==null || busy() || !web(url)) return;
            if (!now && System.nanoTime()-lastUsed<60_000_000_000L) return;
            try {
                Object safe=view.getEngine().executeScript("""
                    window.__simpleEdited === false &&
                    !document.querySelector('iframe:focus, input[type=password], [contenteditable=true]:focus') &&
                    !Array.from(document.querySelectorAll('audio,video')).some(e=>!e.paused&&!e.ended)
                    """);
                if (Boolean.TRUE.equals(safe)) drop();
            } catch (RuntimeException ignored) {}
        }
    }

    private void sleep(boolean now) { for (Site s:List.copyOf(sites)) s.sleepIfSafe(now); }
    private Site add(String url) {
        Site s=new Site();
        sites.add(s); strip.getChildren().add(s.header);
        select(s);
        if (web(url)) s.open(url);
        return s;
    }
    private void select(Site s) {
        if (active!=null && active!=s) {
            active.lastUsed=System.nanoTime();
            active.header.getStyleClass().remove("selected");
        }
        active=s;
        if (!s.header.getStyleClass().contains("selected")) s.header.getStyleClass().add("selected");
        page.getChildren().clear();
        if (s.view==null && web(s.url)) s.open(s.url);
        else if (s.view!=null) page.getChildren().setAll(s.view);
        sync();
        if (!s.draft.isEmpty()) write(s.draft);
        if (s.view==null || !s.draft.isEmpty()) address.requestFocus(); else s.view.requestFocus();
        Platform.runLater(()-> {
            double extent=strip.getWidth()-tabs.getViewportBounds().getWidth();
            if (extent>0) tabs.setHvalue(Math.min(1,s.header.getLayoutX()/extent));
        });
    }
    private void close(Site s) {
        int i=sites.indexOf(s);
        if (i<0) return;
        if (sites.size()==1) {stage.close(); return;}
        if (web(s.url)) {closed.addFirst(s.url); if (closed.size()>15) closed.removeLast();}
        sites.remove(i); strip.getChildren().remove(s.header);
        if (s==active) select(sites.get(Math.min(i,sites.size()-1)));
        s.drop();
    }
    private void reopen() { if (!closed.isEmpty()) add(closed.removeFirst()); }
    private void navigate(int n) {
        if (active.view==null) return;
        WebHistory h=active.view.getEngine().getHistory();
        int i=h.getCurrentIndex()+n;
        if (i>=0 && i<h.getEntries().size()) h.go(n);
    }
    private void reload() {
        if (active.view==null) return;
        WebEngine e=active.view.getEngine();
        if (active.busy()) e.getLoadWorker().cancel(); else e.reload();
    }
    private void zoom(int d) {
        active.zoom=d==0?1:Math.clamp(active.zoom+d*.1,.4,3);
        if (active.view!=null) active.view.setZoom(active.zoom);
    }
    private void item(ContextMenu menu,String title,Runnable run) {
        MenuItem i=new MenuItem(title); i.setOnAction(e -> run.run()); menu.getItems().add(i);
    }
    private void rename(Site s) {
        TextInputDialog dialog=new TextInputDialog(s.nickname);
        dialog.initOwner(stage); dialog.setTitle(NAME); dialog.setHeaderText("Tab umbenennen");
        dialog.showAndWait().ifPresent(n -> {s.nickname=n.strip();s.render();});
    }
    private ContextMenu menu(Site s) {
        ContextMenu menu=new ContextMenu();
        item(menu,"Neuer Tab",()->add(""));
        item(menu,"Tab duplizieren",()->add(s.url));
        if (!closed.isEmpty()) item(menu,"Letzten Tab wieder öffnen",this::reopen);
        item(menu,"Tab umbenennen …",()->rename(s));
        item(menu,s.keep?"Automatisch entladen":"Tab wach halten",()->s.keep=!s.keep);
        item(menu,"Inaktive Tabs entladen",()->sleep(true));
        menu.getItems().add(new SeparatorMenuItem());
        if (web(s.url)) {
            item(menu,"Adresse kopieren",()->copy(s.url));
            item(menu,"Link als Markdown",()->copy("["+s.caption()+"](<"+s.url+">)"));
            item(menu,"Alle Webadressen kopieren",()->copy(String.join("\n",
                sites.stream().map(x->x.url).filter(SimpleBrowser::web).distinct().toList())));
        }
        item(menu,"Tastenkürzel",this::help);
        item(menu,"Tab schließen",()->close(s));
        return menu;
    }
    private void help() {
        Alert a=new Alert(Alert.AlertType.INFORMATION);
        a.initOwner(stage); a.setTitle(NAME); a.setHeaderText("Simple Browser · 0.5");
        a.setContentText("""
            Strg oder ⌘ mit T, W, L und R für Tabs, Adresse und Neuladen
            Umschalt + Strg oder ⌘ + T zum Wiederöffnen
            Alt + ← / → für Zurück und Vorwärts
            F11 für Vollbild, F1 für Hilfe

            !w Wikipedia    !gh GitHub    !yt YouTube
            !img Google Bilder    !maps Google Maps

            Rechtsklick auf einen Tab für weitere Aktionen.
            """);
        a.showAndWait();
    }
    private void key(KeyEvent e) {
        KeyCode code=e.getCode();
        if (code==KeyCode.F11) stage.setFullScreen(!stage.isFullScreen());
        else if (code==KeyCode.F1) help();
        else if (e.isAltDown() && code==KeyCode.LEFT) navigate(-1);
        else if (e.isAltDown() && code==KeyCode.RIGHT) navigate(1);
        else if (code==KeyCode.F5) reload();
        else if (code==KeyCode.ESCAPE && address.isFocused()) {
            active.draft=""; write(active.url); if (active.view!=null) active.view.requestFocus();
        } else if (e.isShortcutDown() || (e.isControlDown() && code==KeyCode.TAB)) {
            switch(code) {
                case T -> {if (e.isShiftDown()) reopen(); else add("");}
                case W -> close(active);
                case L -> {address.requestFocus();address.selectAll();}
                case R -> reload();
                case TAB -> select(sites.get(Math.floorMod(sites.indexOf(active)+(e.isShiftDown()?-1:1),sites.size())));
                case PLUS, EQUALS, ADD -> zoom(1);
                case MINUS, SUBTRACT -> zoom(-1);
                case DIGIT0, NUMPAD0 -> zoom(0);
                default -> {return;}
            }
        } else return;
        e.consume();
    }
    @Override public void start(Stage window) throws Exception {
        stage=window;
        Files.createDirectories(folder.resolve("web"));
        stage.initStyle(StageStyle.UNDECORATED);
        stage.getIcons().add(new Image(Objects.requireNonNull(getClass().getResourceAsStream("/globe.png"))));
        Button exit=button("","Schließen",stage::close,"red");
        Button minimize=button("","Minimieren",()->stage.setIconified(true),"yellow");
        Button expand=button("","Maximieren",()->stage.setMaximized(!stage.isMaximized()),"green");
        HBox dots=new HBox(8,exit,minimize,expand);
        dots.setAlignment(Pos.CENTER); dots.setPadding(new Insets(0,12,0,15));
        strip.setAlignment(Pos.BOTTOM_LEFT);
        tabs.setFitToHeight(true);
        tabs.setHbarPolicy(ScrollPane.ScrollBarPolicy.NEVER);
        tabs.setVbarPolicy(ScrollPane.ScrollBarPolicy.NEVER);
        tabs.setMinWidth(80); tabs.setPrefViewportWidth(0);
        tabs.prefWidthProperty().bind(strip.widthProperty().add(1));
        tabs.setOnScroll(e -> {
            double extent=strip.getWidth()-tabs.getViewportBounds().getWidth();
            if (extent>0) {tabs.setHvalue(Math.clamp(tabs.getHvalue()-(e.getDeltaY()+e.getDeltaX())/extent,0,1)); e.consume();}
        });
        Button plus=button("+","Neuer Tab",()->add(""),"nav");
        plus.setOnContextMenuRequested(e -> menu(active).show(plus,e.getScreenX(),e.getScreenY()));
        Region space=new Region();
        HBox.setHgrow(space,Priority.ALWAYS);
        HBox top=new HBox(4,dots,tabs,plus,space);
        top.setMinHeight(44); top.setAlignment(Pos.CENTER_LEFT); top.getStyleClass().add("top");
        top.setOnMousePressed(e -> {anchorX=e.getScreenX()-stage.getX();anchorY=e.getScreenY()-stage.getY();});
        top.setOnMouseDragged(e->{
            if (!stage.isMaximized() && e.isPrimaryButtonDown()) {
                stage.setX(e.getScreenX()-anchorX);stage.setY(e.getScreenY()-anchorY);
            }
        });
        space.setOnMouseClicked(e -> {if(e.getClickCount()==2) expand.fire();});
        back=button("←","Zurück",()->navigate(-1),"nav");
        forward=button("→","Vorwärts",()->navigate(1),"nav");
        refresh=button("↻","Neu laden",this::reload,"nav");
        address.setPromptText("Mit Google suchen oder Adresse eingeben");
        address.setOnAction(e -> {
            String dest=target(address.getText());
            if (web(dest)) active.open(dest); else address.selectAll();
        });
        address.textProperty().addListener((o,old,s)->{if(!writing && active!=null) active.draft=s;});
        address.focusedProperty().addListener((o,old,focus)->{
            if (!focus && active!=null && active.view!=null) {active.draft="";write(active.url);}
        });
        HBox tools=new HBox(4,back,forward,refresh,address);
        tools.getStyleClass().add("tools"); tools.setAlignment(Pos.CENTER_LEFT);
        HBox.setHgrow(address,Priority.ALWAYS);
        VBox header=new VBox(top,tools);
        BorderPane content=new BorderPane(page,header,null,null,null);
        Region handle=new Region(); handle.setMaxSize(13,13); handle.setCursor(Cursor.SE_RESIZE);
        handle.setOnMouseDragged(e->{
            if (!stage.isMaximized()) {
                stage.setWidth(Math.max(450,e.getScreenX()-stage.getX()+5));
                stage.setHeight(Math.max(280,e.getScreenY()-stage.getY()+5));
            }
        });
        StackPane.setAlignment(handle,Pos.BOTTOM_RIGHT);
        Scene scene=new Scene(new StackPane(content,handle),1080,720);
        scene.getStylesheets().add(Objects.requireNonNull(getClass().getResource("/browser.css")).toExternalForm());
        scene.addEventFilter(KeyEvent.KEY_PRESSED,this::key);
        stage.setScene(scene); stage.setMinWidth(450);stage.setMinHeight(280);
        stage.fullScreenProperty().addListener((o,old,value)->{
            header.setVisible(!value); header.setManaged(!value);handle.setVisible(!value);
        });
        add("");
        if (getParameters().getRaw().contains("--smoke")) {
            if(!target("!gh a b").equals("https://github.com/search?q=a+b") ||
               !target("example.org").equals("https://example.org") || !target("file:///abc").isEmpty())
                throw new AssertionError("Navigation");
            var first=active;
            add(""); close(active);
            if(active!=first || first.view!=null) throw new AssertionError("Blank tabs");
            WebEngine e=first.build();
            e.getLoadWorker().stateProperty().addListener((prop,old,state)->{
                if(state==Worker.State.SUCCEEDED) {
                    if(!"ok".equals(e.executeScript("document.title"))) throw new AssertionError();
                    System.out.println("PASS: shortcuts, tabs and WebKit rendering");
                    Platform.exit();
                }
            });
            e.loadContent("<title>ok</title><p>Simple Browser</p>");
            return;
        }
        for (String arg:getParameters().getRaw()) if(web(arg)) {
            if(active.view==null) active.open(arg); else add(arg);
        }
        clock.setCycleCount(Animation.INDEFINITE);
        clock.play();
        stage.show();
    }
    @Override public void stop(){ clock.stop(); }
    public static void main(String[] args) { launch(args); }
}
