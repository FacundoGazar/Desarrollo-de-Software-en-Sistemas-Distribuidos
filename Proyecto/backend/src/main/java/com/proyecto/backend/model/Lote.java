package com.proyecto.backend.model;

import jakarta.persistence.CascadeType;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.FetchType;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.JoinColumn;
import jakarta.persistence.ManyToOne;
import jakarta.persistence.OneToMany;
import jakarta.persistence.Table;
import lombok.*;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

@Entity
@Table(name = "lote")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class Lote {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, length = 150)
    private String titulo;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false)
    private EstadoLote estado;

    /** Intención persistida antes de sincronizar con SN; permite reintentar la misma decisión. */
    private Boolean decisionMunicipal;

    private LocalDateTime fechaDecisionMunicipal;

    private String usuarioDecisionMunicipal;

    private String usuarioDecisionMunicipalId;

    /** Identidad estable de la tarea: un reintento no ejecuta otra tarea del caso. */
    private String tareaDecisionBonitaId;

    @Column(name = "fecha_creacion", nullable = false)
    private LocalDateTime fechaCreacion;

    /** Ventana de recepción de ofertas de este lote: cada publicación conserva la suya. */
    @Column(name = "fecha_apertura_ofertas")
    private LocalDateTime fechaAperturaOfertas;

    @Column(name = "fecha_cierre_ofertas")
    private LocalDateTime fechaCierreOfertas;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "emergencia_id", nullable = false)
    private Emergencia emergencia;

    @OneToMany(mappedBy = "lote", cascade = CascadeType.ALL, orphanRemoval = true)
    @Builder.Default
    private List<ItemLote> items = new ArrayList<>();

    /**
     * Cancelado porque la ventana venció sin ofertas: no pasó por la validación del SN (que en "sin recursos" deja
     * fechaDecisionMunicipal) ni por la decisión municipal (que en un rechazo deja decisionMunicipal = false).
     */
    public boolean canceladoSinOfertas() {
        return estado == EstadoLote.CANCELADO && decisionMunicipal == null && fechaDecisionMunicipal == null;
    }

    public void agregarItem(ItemLote item) {
        items.add(item);
        item.setLote(this);
    }
}
